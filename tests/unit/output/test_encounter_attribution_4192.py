"""The encounter attribution index of a FHIR bundle (Issue #4192).

``EncounterAttribution`` holds, once per record, what the ED re-attribution
walker decides with: the inpatient encounter of a stay admitted through the
ED, its bridge encounter and the ED window. ``encounter_for`` answers which
encounter a resource the builders attach to the inpatient encounter ends up
on. The corpus test runs forced via-ED stays of the refactoring corpus
(``tests/refactor_corpus/scenarios/``) and checks, for every resource the
walker sees on the inpatient encounter, that ``encounter_for`` gives the
encounter the walker leaves on it.
"""

from __future__ import annotations

import importlib.util
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from clinosim import fired_counters
from clinosim.modules.output.fhir_r4 import builder
from clinosim.modules.output.fhir_r4.encounters.encounter import resolve_encounter_id
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.ed_reattribution import (
    ED_DOC_TYPE_LOINC,
    EncounterAttribution,
    _clinical_time,
    _imaging_report_time,
    reattribute_ed_phase_by_time,
    reattribute_encounter_to_ed_bridge,
)

pytestmark = pytest.mark.unit

_RUNNER = Path(__file__).resolve().parents[2] / "refactor_corpus" / "run_corpus.py"
_spec = importlib.util.spec_from_file_location("refactor_corpus_runner_4192", _RUNNER)
assert _spec is not None and _spec.loader is not None
runner = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(runner)

# Via-ED stays that together emit every type the walker routes (orders,
# results, doses, procedures, imaging studies and reports, ED documents).
_SCENARIOS = (
    "antibiotic_hospital_acquired_pneumonia",
    "anticoagulation_pe",
    "permissive_hypertension_stroke",
    "triple_antithrombotic_acute_mi",
)
_IMAGING_REPORT_LOINC = "18748-4"
_ADM = "2026-03-24T12:00:00"


def _refs(resource: dict) -> list[dict]:
    """Every Encounter reference element of a resource: top level, MAR ``context``,
    DocumentReference ``context.encounter[]``."""
    out: list[dict] = []
    for key in ("encounter", "context"):
        value = resource.get(key)
        if isinstance(value, dict) and "reference" in value:
            out.append(value)
        if isinstance(value, dict):
            out.extend(r for r in value.get("encounter") or [] if isinstance(r, dict))
    return out


def _doc_type(resource: dict) -> str | None:
    codes = [c.get("code") for c in (resource.get("type") or {}).get("coding") or [] if isinstance(c, dict)]
    for code in codes:
        if code in ED_DOC_TYPE_LOINC or code == _IMAGING_REPORT_LOINC:
            return code
    return codes[0] if codes else None


def _walk_corpus(country: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[tuple[dict, str, str, Any]]:
    """(resource, reference before the walker, after it, ctx) for every resource of the scenarios."""
    seen: list[tuple[dict, str, str, Any]] = []
    before: dict[int, list[str]] = {}
    doc_walker = builder._reattribute_encounter_to_ed_bridge
    time_walker = builder._reattribute_ed_phase_by_time

    def first(resource: dict, ctx: Any) -> None:
        before[id(resource)] = [r.get("reference", "") for r in _refs(resource)]
        doc_walker(resource, ctx)

    def second(resource: dict, ctx: Any) -> None:
        time_walker(resource, ctx)
        for pre, ref in zip(before.pop(id(resource)), _refs(resource), strict=True):
            seen.append((resource, pre, ref.get("reference", ""), ctx))

    monkeypatch.setattr(builder, "_reattribute_encounter_to_ed_bridge", first)
    monkeypatch.setattr(builder, "_reattribute_ed_phase_by_time", second)
    scenarios = {s["id"]: s for s in runner.load_scenarios()}
    for sid in _SCENARIOS:
        dataset = runner._forced_dataset(scenarios[sid], country)
        runner._write_outputs(dataset, tmp_path / sid, country)
    return seen


@pytest.mark.parametrize("country", ["US", "JP"])
def test_encounter_for_gives_the_encounter_the_walker_leaves(country, tmp_path, monkeypatch):
    seen = _walk_corpus(country, tmp_path, monkeypatch)
    checked = rerouted = 0
    for resource, pre, post, ctx in seen:
        att = ctx.encounter_attribution
        assert isinstance(att, EncounterAttribution)
        if pre != f"Encounter/{resolve_encounter_id(att.primary_id)}":
            continue  # attached elsewhere by its builder: the walker leaves it alone
        report_at = _imaging_report_time(resource, ctx)
        at = report_at if report_at is not None else _clinical_time(resource)
        expected = att.encounter_for(resource["resourceType"], at, _doc_type(resource))
        assert post == f"Encounter/{resolve_encounter_id(expected)}", (resource["resourceType"], resource.get("id"))
        checked += 1
        rerouted += post != pre
    assert checked > 0 and rerouted > 0, (checked, rerouted)


_VIA_ED = {"encounters": [{"encounter_id": "ENC-1", "admit_source": "emd", "admission_datetime": _ADM}]}
_NOT_VIA_ED = {"encounters": [{"encounter_id": "ENC-1", "admit_source": "outp", "admission_datetime": _ADM}]}


def test_attribution_of_a_via_ed_stay():
    att = EncounterAttribution.of_record(_VIA_ED)
    assert (att.primary_id, att.imp_id, att.bridge_id) == ("ENC-1", "ENC-1", "ENC-1-ED")
    assert att.ed_window is not None and att.ed_window[1] == datetime(2026, 3, 24, 12, 0)
    in_ed = att.ed_window[0]
    assert att.encounter_for("Observation", in_ed, None) == "ENC-1-ED"
    assert att.encounter_for("Observation", att.ed_window[1], None) == "ENC-1"  # half-open window
    assert att.encounter_for("Observation", None, None) == "ENC-1"
    assert att.encounter_for("Composition", in_ed, _IMAGING_REPORT_LOINC) == "ENC-1-ED"
    assert att.encounter_for("Composition", in_ed, "11506-3") == "ENC-1"  # other documents stay type-routed
    for code in ED_DOC_TYPE_LOINC:
        assert att.encounter_for("DocumentReference", None, code) == "ENC-1-ED"
    assert att.encounter_for("Condition", in_ed, None) == "ENC-1"


def test_attribution_of_a_stay_not_via_ed():
    att = EncounterAttribution.of_record(_NOT_VIA_ED)
    assert (att.primary_id, att.imp_id, att.bridge_id, att.ed_window) == ("ENC-1", None, None, None)
    assert att.encounter_for("DocumentReference", None, next(iter(ED_DOC_TYPE_LOINC))) == "ENC-1"
    assert EncounterAttribution.of_record({"encounters": []}).primary_id == ""


def test_the_walker_reads_the_attribution_on_the_context():
    """A context whose attribution says "not via ED" is not re-routed even if its record is."""
    ctx = BundleContext(
        record=_VIA_ED,
        country="US",
        roster_map={},
        hospital_config={},
        patient_data={},
        patient_id="P",
        is_readmission=False,
        prior_encounter_id=None,
        primary_dx_code="",
        admit_dx_code="",
        admit_dx_system="",
        primary_enc_id="ENC-1",
        patient_sex="",
        encounter_attribution=EncounterAttribution.of_record(_NOT_VIA_ED),
    )
    imp_ref = f"Encounter/{resolve_encounter_id('ENC-1')}"
    doc = {"resourceType": "Composition", "type": {"coding": [{"code": next(iter(ED_DOC_TYPE_LOINC))}]}}
    doc["encounter"] = {"reference": imp_ref}
    reattribute_encounter_to_ed_bridge(doc, ctx)
    assert doc["encounter"]["reference"] == imp_ref
    assert not hasattr(ctx, "_ed_imp_id_cache") and not hasattr(ctx, "_ed_window_cache")


def test_each_rewrite_is_counted():
    fired_counters.reset()
    ctx = BundleContext(
        record=_VIA_ED,
        country="US",
        roster_map={},
        hospital_config={},
        patient_data={},
        patient_id="P",
        is_readmission=False,
        prior_encounter_id=None,
        primary_dx_code="",
        admit_dx_code="",
        admit_dx_system="",
        primary_enc_id="ENC-1",
        patient_sex="",
    )
    imp_ref = f"Encounter/{resolve_encounter_id('ENC-1')}"
    doc = {"resourceType": "DocumentReference", "type": {"coding": [{"code": next(iter(ED_DOC_TYPE_LOINC))}]}}
    doc["context"] = {"encounter": [{"reference": imp_ref}]}
    obs = {
        "resourceType": "Observation",
        "effectiveDateTime": "2026-03-24T11:59:00",
        "encounter": {"reference": imp_ref},
    }
    late = {"resourceType": "Observation", "effectiveDateTime": _ADM, "encounter": {"reference": imp_ref}}
    for resource in (doc, obs, late):
        reattribute_encounter_to_ed_bridge(resource, ctx)
        reattribute_ed_phase_by_time(resource, ctx)
        reattribute_encounter_to_ed_bridge(resource, ctx)  # idempotent: not counted again
        reattribute_ed_phase_by_time(resource, ctx)
    counts = fired_counters.snapshot()
    assert counts.get("fhir.ed_reattribution.by_doc_type") == 1
    assert counts.get("fhir.ed_reattribution.by_time") == 1
    assert isinstance(ctx.encounter_attribution, EncounterAttribution)  # filled on first use
    fired_counters.reset()
