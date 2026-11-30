"""The FHIR builders set the ED-routed encounter themselves (Issue #4193).

The builders of results, reports, imaging studies and reports, doses,
procedures and the ED documents ask the record's ``EncounterAttribution``
(``attributed_encounter_id``) for the encounter of each resource they emit, so
the ED re-attribution walker of ``builder.py`` rewrites none of them. Only the
MedicationRequest and the ServiceRequest are still moved by the walker: it also
names the ED physician as their requester, in a form (no ``display``) a builder
cannot reproduce, because the Practitioner display fill of ``_finalize_resource``
runs between the builder and the walker.

The corpus test runs forced via-ED stays of the refactoring corpus
(``tests/refactor_corpus/scenarios/``) and checks, before the walker runs, that
every resource of those types dated in the ED window references the ED bridge.
"""

from __future__ import annotations

import copy
import importlib.util
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from clinosim import fired_counters
from clinosim.modules.output.fhir_r4 import builder
from clinosim.modules.output.fhir_r4.encounters.encounter import resolve_encounter_id
from clinosim.modules.output.fhir_r4.lib.ed_reattribution import (
    ED_DOC_TYPE_LOINC,
    EncounterAttribution,
    _clinical_time,
    _encounter_field,
    _imaging_report_time,
    attributed_encounter_id,
    time_in_ed_window,
)

pytestmark = pytest.mark.unit

_RUNNER = Path(__file__).resolve().parents[2] / "refactor_corpus" / "run_corpus.py"
_spec = importlib.util.spec_from_file_location("refactor_corpus_runner_4193", _RUNNER)
assert _spec is not None and _spec.loader is not None
runner = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(runner)

# Via-ED stays that together emit every type the ED routing covers.
_SCENARIOS = (
    "antibiotic_hospital_acquired_pneumonia",
    "anticoagulation_pe",
    "permissive_hypertension_stroke",
    "triple_antithrombotic_acute_mi",
)
# Issue #4234: the orders are routed (and their requester named) by their
# builders too, so the walker moves nothing.
_WALKER_ROUTED_TYPES: frozenset[str] = frozenset()
# Routed by their builders: every time-routed type.
_BUILDER_ROUTED_TYPES = frozenset(
    {
        "Observation",
        "DiagnosticReport",
        "MedicationAdministration",
        "Procedure",
        "ImagingStudy",
        "MedicationRequest",
        "ServiceRequest",
    }
)
_ADM = "2026-03-24T12:00:00"


def _walk_corpus(country: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[list, list[str]]:
    """((resource as its builder left it, ctx), resource type of each walker rewrite)."""
    built: list[tuple[dict, Any]] = []
    rewritten: list[str] = []
    time_walker = builder._reattribute_ed_phase_by_time

    def walk(resource: dict, ctx: Any) -> None:
        before = copy.deepcopy(resource)
        built.append((before, ctx))
        time_walker(resource, ctx)
        if resource != before:
            rewritten.append(resource["resourceType"])

    monkeypatch.setattr(builder, "_reattribute_ed_phase_by_time", walk)
    scenarios = {s["id"]: s for s in runner.load_scenarios()}
    for sid in _SCENARIOS:
        dataset = runner._forced_dataset(scenarios[sid], country)
        runner._write_outputs(dataset, tmp_path / sid, country)
    return built, rewritten


def _ref(resource: dict) -> str:
    value = resource.get(_encounter_field(resource))
    if isinstance(value, dict):
        return str(value.get("reference", ""))
    context = resource.get("context")
    refs = context.get("encounter") if isinstance(context, dict) else None
    return str(refs[0].get("reference", "")) if refs else ""


def _ed_doc(resource: dict) -> bool:
    codes = {c.get("code") for c in (resource.get("type") or {}).get("coding") or [] if isinstance(c, dict)}
    return resource["resourceType"] in ("Composition", "DocumentReference") and bool(codes & ED_DOC_TYPE_LOINC)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_builders_leave_the_walker_only_the_orders(country, tmp_path, monkeypatch):
    built, rewritten = _walk_corpus(country, tmp_path, monkeypatch)
    assert set(rewritten) <= _WALKER_ROUTED_TYPES, sorted(set(rewritten) - _WALKER_ROUTED_TYPES)

    on_bridge = 0
    for resource, ctx in built:
        att = ctx.encounter_attribution
        assert isinstance(att, EncounterAttribution)
        if att.imp_id is None or att.bridge_id is None:
            continue
        ref = _ref(resource)
        stay_refs = {f"Encounter/{resolve_encounter_id(e)}" for e in (att.imp_id, att.bridge_id)}
        if ref not in stay_refs:
            continue  # attached to another encounter of the record
        bridge = f"Encounter/{resolve_encounter_id(att.bridge_id)}"
        rtype = resource["resourceType"]
        report_at = _imaging_report_time(resource, ctx)
        if rtype in _BUILDER_ROUTED_TYPES or report_at is not None:
            at = report_at if report_at is not None else _clinical_time(resource)
            in_ed = time_in_ed_window(att.ed_window, at)
            assert (ref == bridge) == in_ed, (rtype, resource.get("id"), at)
            on_bridge += in_ed
        elif _ed_doc(resource):
            assert ref == bridge, (rtype, resource.get("id"))
            on_bridge += 1
    assert on_bridge > 0


_VIA_ED = {"encounters": [{"encounter_id": "ENC-1", "admit_source": "emd", "admission_datetime": _ADM}]}
_NOT_VIA_ED = {"encounters": [{"encounter_id": "ENC-1", "admit_source": "outp", "admission_datetime": _ADM}]}


def test_attributed_encounter_id():
    fired_counters.reset()
    att = EncounterAttribution.of_record(_VIA_ED)
    in_ed = "2026-03-24T11:59:00+09:00"
    assert attributed_encounter_id(att, "ENC-1", "Observation", in_ed) == "ENC-1-ED"
    assert attributed_encounter_id(att, "ENC-1", "Observation", datetime(2026, 3, 24, 11, 59)) == "ENC-1-ED"
    assert attributed_encounter_id(att, "ENC-1", "Observation", _ADM) == "ENC-1"  # half-open window
    assert attributed_encounter_id(att, "ENC-1", "Observation", "2026-03-24") == "ENC-1"  # a date is no time
    assert attributed_encounter_id(att, "ENC-1", "Observation", None) == "ENC-1"
    assert attributed_encounter_id(att, "ENC-OP", "Observation", in_ed) == "ENC-OP"  # another encounter
    assert attributed_encounter_id(att, "ENC-1", "Condition", in_ed) == "ENC-1"  # not time-routed
    code = next(iter(ED_DOC_TYPE_LOINC))
    assert attributed_encounter_id(att, "ENC-1", "DocumentReference", None, code) == "ENC-1-ED"
    assert attributed_encounter_id(None, "ENC-1", "Observation", in_ed) == "ENC-1"  # no bundle context
    not_via_ed = EncounterAttribution.of_record(_NOT_VIA_ED)
    assert attributed_encounter_id(not_via_ed, "ENC-1", "Observation", in_ed) == "ENC-1"
    assert fired_counters.snapshot().get("fhir.ed_attribution.by_builder") == 3
    fired_counters.reset()
