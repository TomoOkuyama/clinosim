"""An Immunization and a culture's resources are named by stable facts, not list position (Issue #4391).

Adding, dropping or reordering another immunization or culture of the record
must not rename the others, nor the Specimen, organism and susceptibility
Observations and DiagnosticReport built from a culture.
"""

from __future__ import annotations

import re

import pytest

from clinosim.modules.output.fhir_r4.labs.microbiology import _bb_microbiology
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.procedures.immunization import _bb_immunizations

pytestmark = pytest.mark.unit

_FHIR_ID = re.compile(r"^[A-Za-z0-9\-.]{1,64}$")


def _ctx(record: dict) -> BundleContext:
    return BundleContext(
        record=record,
        country="US",
        roster_map={},
        hospital_config={},
        patient_data={"date_of_birth": "1980-01-01"},
        patient_id="P1",
        is_readmission=False,
        prior_encounter_id=None,
        primary_dx_code="",
        admit_dx_code="",
        admit_dx_system="",
        primary_enc_id="E1",
        patient_sex="M",
    )


def _imm(cvx: str, date: str) -> dict:
    return {"vaccine_cvx": cvx, "occurrence_date": date, "status": "completed"}


def _imm_ids(imms: list[dict]) -> dict[tuple[str, str], list[str]]:
    out: dict[tuple[str, str], list[str]] = {}
    for imm, r in zip(imms, _bb_immunizations(_ctx({"immunizations": imms}))):
        out.setdefault((imm["vaccine_cvx"], imm["occurrence_date"]), []).append(r["id"])
    return out


def _imms() -> list[dict]:
    return [_imm("141", "2025-10-01"), _imm("33", "2025-11-01"), _imm("141", "2026-10-01")]


def test_immunization_ids_survive_insertion_removal_and_reordering() -> None:
    imms = _imms()
    full = _imm_ids(imms)
    assert len({i for v in full.values() for i in v}) == 3
    dropped = _imm_ids(imms[1:])
    assert all(full[k] == v for k, v in dropped.items())
    inserted = _imm_ids([_imm("115", "2025-01-01"), *imms])
    assert all(inserted[k] == v for k, v in full.items())
    assert _imm_ids(list(reversed(imms))) == full


def test_identical_immunizations_are_told_apart_by_rank_not_position() -> None:
    twin = _imm("141", "2025-10-01")
    ids = _imm_ids([twin, dict(twin)])[("141", "2025-10-01")]
    assert len(ids) == 2 and len(set(ids)) == 2
    assert _imm_ids([_imm("33", "2025-01-01"), twin, dict(twin)])[("141", "2025-10-01")] == ids


def test_immunization_key_is_kept_as_identifier() -> None:
    (r,) = _bb_immunizations(_ctx({"immunizations": [_imm("141", "2025-10-01")]}))
    assert r["identifier"][0]["value"] == "P1-141-20251001"
    assert _FHIR_ID.match(r["id"])


def _culture(specimen: str, collected: str, abx: tuple[str, ...] = ("19000-9", "18864-9")) -> dict:
    return {
        "specimen": specimen,
        "specimen_snomed": "119297000",
        "test_loinc": "600-7",
        "encounter_id": "E1",
        "collected_datetime": collected,
        "reported_datetime": "2025-12-03T09:00:00",
        "growth": True,
        "organism_snomed": "3092008",
        "susceptibilities": [{"antibiotic_loinc": a, "interpretation": "S"} for a in abx],
    }


def _by_key(cultures: list[dict]) -> dict[tuple[str, str], list[str]]:
    """``(specimen, collected)`` -> ids of the culture's resources (Specimen, organism, susceptibilities, report)."""
    resources = _bb_microbiology(_ctx({"microbiology": cultures}))
    per = len(resources) // len(cultures)
    out: dict[tuple[str, str], list[str]] = {}
    # resources are emitted culture by culture, in order
    for n, mb in enumerate(cultures):
        out.setdefault((mb["specimen"], mb["collected_datetime"]), []).extend(
            r["id"] for r in resources[n * per : (n + 1) * per]
        )
    return out


def _cultures() -> list[dict]:
    return [_culture("blood", "2025-12-02T08:00:00"), _culture("urine", "2025-12-02T09:30:00")]


def test_culture_resource_ids_survive_insertion_and_removal() -> None:
    cs = _cultures()
    full = _by_key(cs)
    assert _by_key(cs[1:]) == {k: v for k, v in full.items() if k in {("urine", "2025-12-02T09:30:00")}}
    extra = _culture("sputum", "2025-12-01T07:00:00")
    inserted = _by_key([extra, *cs])
    assert all(inserted[k] == v for k, v in full.items())
    assert _by_key(list(reversed(cs))) == full


def _sus_by_antibiotic(cultures: list[dict]) -> dict[str, str]:
    out: dict[str, str] = {}
    for r in _bb_microbiology(_ctx({"microbiology": cultures})):
        if r["resourceType"] != "Observation" or not r["id"].startswith("mb-sus"):
            continue
        out[r["code"]["coding"][0]["code"]] = r["id"]
    return out


def test_susceptibility_ids_follow_the_antibiotic_not_its_position() -> None:
    a = _sus_by_antibiotic([_culture("blood", "2025-12-02T08:00:00", ("19000-9", "18864-9"))])
    b = _sus_by_antibiotic([_culture("blood", "2025-12-02T08:00:00", ("18864-9", "19000-9"))])
    assert len(a) == 2 and a == b


def test_twin_cultures_are_distinct_whatever_precedes_them() -> None:
    twin = _culture("blood", "2025-12-02T08:00:00")
    resources = _bb_microbiology(_ctx({"microbiology": [twin, dict(twin)]}))
    ids = [r["id"] for r in resources]
    assert len(ids) == len(set(ids))
    earlier = _culture("urine", "2025-12-01T08:00:00")
    with_earlier = _bb_microbiology(_ctx({"microbiology": [earlier, twin, dict(twin)]}))
    assert ids == [r["id"] for r in with_earlier][len(with_earlier) - len(resources) :]


def test_specimen_key_identifier_and_references_are_consistent() -> None:
    resources = _bb_microbiology(_ctx({"microbiology": _cultures()}))
    ids = {f"{r['resourceType']}/{r['id']}" for r in resources}
    assert len(ids) == len(resources)
    spec = next(r for r in resources if r["resourceType"] == "Specimen")
    assert spec["identifier"][-1]["value"] == "E1-blood-20251202T080000"
    for r in resources:
        specimens = r.get("specimen", [])
        for sp in specimens if isinstance(specimens, list) else [specimens]:
            assert sp["reference"] in ids
        for res in r.get("result", []) or []:
            assert res["reference"] in ids
