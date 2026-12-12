"""Integration tests: ServiceRequest end-to-end (PR1)."""

import json
import subprocess
import tempfile
from pathlib import Path

import pytest

from clinosim.modules.output.fhir_r4 import available_builders
from tests.integration._sr_helpers import run_generate


@pytest.mark.integration
def test_service_request_builder_registered():
    """_bb_service_requests must appear in the builder registry after import."""
    builders = available_builders()
    assert "_bb_service_requests" in builders


@pytest.mark.integration
def test_full_pipeline_emits_service_request_no_crash():
    """Verify _bb_service_requests does NOT crash on production-style dict CIF
    (json.load path) and produces a non-empty ServiceRequest.ndjson.

    Uses 'generate --format fhir-r4' so CIF is read back from JSON on disk,
    reproducing the exact production code path that crashed before Fix 1.
    """
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out"
        result = subprocess.run(
            [
                "python",
                "-m",
                "clinosim.simulator.cli",
                "generate",
                "--country",
                "US",
                "--population",
                "5",
                "--seed",
                "42",
                "--format",
                "fhir-r4",
                "--output",
                str(out),
            ],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, f"generate failed (returncode={result.returncode}):\n{result.stderr}"

        # The fhir-r4 output lands in a sub-directory named after the format.
        # Walk for ServiceRequest.ndjson wherever the adapter wrote it.
        sr_files = list(out.rglob("ServiceRequest.ndjson"))
        assert len(sr_files) > 0, (
            "ServiceRequest.ndjson not found under output — builder may not be registered "
            f"or population too small. stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
        sr_file = sr_files[0]
        lines = [ln for ln in sr_file.read_text().splitlines() if ln.strip()]
        assert len(lines) > 0, "ServiceRequest.ndjson is empty — no lab orders were emitted for p=5 cohort"
        # Verify each line is valid JSON with correct resourceType.
        for ln in lines:
            resource = json.loads(ln)
            assert resource["resourceType"] == "ServiceRequest"
            assert resource.get("id", "").startswith("sr-")


@pytest.mark.integration
def test_full_pipeline_diagnostic_report_basedon():
    """Verify DiagnosticReport panel resources carry basedOn → ServiceRequest.

    Runs the same generate-then-inspect pipeline as above. Finds all
    DiagnosticReport resources with an id matching ``dr-{panel}-*`` (panel
    reports), verifies each carries ``basedOn`` referencing a ServiceRequest
    whose id actually appears in ServiceRequest.ndjson (referential integrity).
    """
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out"
        result = subprocess.run(
            [
                "python",
                "-m",
                "clinosim.simulator.cli",
                "generate",
                "--country",
                "US",
                "--population",
                "5",
                "--seed",
                "42",
                "--format",
                "fhir-r4",
                "--output",
                str(out),
            ],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, f"generate failed (returncode={result.returncode}):\n{result.stderr}"

        # Collect all emitted ServiceRequest ids for referential integrity check.
        sr_ids: set[str] = set()
        for sr_file in out.rglob("ServiceRequest.ndjson"):
            for ln in sr_file.read_text().splitlines():
                if ln.strip():
                    sr_ids.add(json.loads(ln)["id"])

        # Collect DiagnosticReport panel resources (id = dr-{panel}-{enc}-{seq}).
        dr_files = list(out.rglob("DiagnosticReport.ndjson"))
        assert len(dr_files) > 0, "DiagnosticReport.ndjson not found — builder may not be registered"
        panel_drs = []
        for dr_file in dr_files:
            for ln in dr_file.read_text().splitlines():
                if not ln.strip():
                    continue
                r = json.loads(ln)
                # Panel DRs have id = dr-{panel_name_lower}-{enc_id}-{seq};
                # microbiology DRs have id = dr-mb-*. Both get basedOn in PR1.
                # Filter to lab-panel DRs only (not microbiology).
                rid = r.get("id", "")
                if rid.startswith("dr-") and not rid.startswith("dr-mb-"):
                    panel_drs.append(r)

        if not panel_drs:
            pytest.skip("No lab-panel DiagnosticReports emitted for p=5 cohort — skip")

        for dr in panel_drs:
            assert "basedOn" in dr, f"DiagnosticReport/{dr.get('id')} missing basedOn"
            assert len(dr["basedOn"]) >= 1, f"DiagnosticReport/{dr.get('id')} has empty basedOn list"
            for ref_entry in dr["basedOn"]:
                ref = ref_entry["reference"]
                assert ref.startswith("ServiceRequest/"), (
                    f"basedOn reference {ref!r} does not start with 'ServiceRequest/'"
                )
                sr_id = ref.removeprefix("ServiceRequest/")
                assert sr_id in sr_ids, (
                    f"DiagnosticReport/{dr.get('id')} basedOn {ref!r} → "
                    f"ServiceRequest/{sr_id} not found in ServiceRequest.ndjson"
                )


@pytest.mark.integration
def test_run_beta_emits_service_request_ndjson_us():
    """run_beta US 100-patient cohort emits non-empty ServiceRequest.ndjson."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out"
        run_generate("US", 100, 42, out)
        sr_files = list(out.rglob("ServiceRequest.ndjson"))
        assert sr_files, "ServiceRequest.ndjson not found under output"
        lines = [ln for ln in sr_files[0].read_text().splitlines() if ln.strip()]
        assert len(lines) > 0, "ServiceRequest.ndjson must be non-empty"
        # Validate structure of first resource. Accept any FHIR R4 SR.intent
        # value emitted by _sr_intent_from_clinical_intent (order /
        # instance-order / original-order); the first line's specific intent
        # shifts with any RNG-visible cohort change (session 44).
        # A portable medical order (POLST / DNR, intent ``directive``) is not a placed order and
        # carries no placer identifier, so the structure check reads the first placed order.
        srs = [json.loads(ln) for ln in lines]
        assert all(r["intent"] in {"order", "instance-order", "original-order", "directive"} for r in srs)
        sr = next(r for r in srs if r["intent"] != "directive")
        assert sr["resourceType"] == "ServiceRequest"
        assert "identifier" in sr
        plac = sr["identifier"][0]["type"]["coding"][0]
        assert plac["code"] == "PLAC"


@pytest.mark.integration
def test_run_beta_emits_service_request_jp_with_ja_label():
    """JP cohort: SR.category SNOMED 108252007 (lab) keeps its Japanese label
    ("臨床検査") — after P2 A the `display` on the SNOMED coding is stripped
    (HAPI Validator rejects Japanese `display` on the SNOMED CodeSystem as
    "Wrong Display Name") and the label survives in the enclosing
    CodeableConcept's `text` field.
    """
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out"
        run_generate("JP", 100, 42, out)
        sr_files = list(out.rglob("ServiceRequest.ndjson"))
        assert sr_files, "ServiceRequest.ndjson not found for JP cohort"
        # CY7-05 (structural): ED encounter emit added imaging SRs to the JP
        # cohort with SNOMED 363679005 "画像診断" category — this test
        # validates the LAB category localization only, so imaging SRs are
        # filtered out here (the imaging category localization is
        # separately covered by test_run_beta_emits_service_request_jp_imaging).
        for line in sr_files[0].read_text().splitlines():
            if not line.strip():
                continue
            sr = json.loads(line)
            entry = next(
                (e for e in sr["category"] if any(c.get("code") == "108252007" for c in e.get("coding", []))),
                None,
            )
            if entry is None:
                continue  # not a lab SR (imaging / other) — skip
            snomed = next(c for c in entry["coding"] if c.get("code") == "108252007")
            # SNOMED is English-only: the coding carries its English display
            # (code-mapping spec §5.3, Issue #3026), never a Japanese one.
            assert snomed.get("display") == "Laboratory procedure", (
                f"SNOMED 108252007 display: {snomed.get('display')!r}"
            )
            # CodeableConcept.text preserves the Japanese label.
            assert entry.get("text") == "臨床検査", f"Expected category.text '臨床検査', got {entry.get('text')!r}"
            break  # one sample is sufficient
