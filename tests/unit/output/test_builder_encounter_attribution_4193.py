"""The FHIR builders set the ED-routed encounter themselves (Issues #4193, #4234).

Every builder of a resource the ED routing covers asks the record's
``EncounterAttribution`` for the encounter of each resource it emits
(``attributed_encounter_id``; the order builders through ``attributed_order``,
which also names the ED requester). No post-build walker rewrites an encounter
reference any more: the invariant below is the rule that walker enforced.

The corpus test runs forced via-ED stays of the refactoring corpus
(``tests/refactor_corpus/scenarios/``) and checks every resource the bundle
builders emit on the inpatient or ED encounter of a via-ED stay: it references
the encounter ``EncounterAttribution.encounter_for`` gives for its type, its
clinical time and its document type.
"""

from __future__ import annotations

import functools
import importlib.util
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from clinosim import fired_counters
from clinosim.locale.loinc_policy import load_loinc_policy
from clinosim.modules.output.fhir_r4 import builder
from clinosim.modules.output.fhir_r4.encounters.encounter import resolve_encounter_id
from clinosim.modules.output.fhir_r4.lib.ed_reattribution import (
    ED_DOC_TYPE_LOINC,
    EncounterAttribution,
    attributed_encounter_id,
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
# Types routed by their own clinical time (``_TIME_ROUTED_TYPES``).
_TIME_ROUTED_TYPES = frozenset(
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
_IMAGING_REPORT_LOINC = "18748-4"
_ADM = "2026-03-24T12:00:00"
# Clinical-time fields in precedence order: (top-level field, Period field).
_CLINICAL_TIME_FIELDS: tuple[tuple[str, str | None], ...] = (
    ("effectiveDateTime", None),
    ("effectivePeriod", "start"),
    ("effectiveInstant", None),
    ("performedDateTime", None),
    ("performedPeriod", "start"),
    ("authoredOn", None),
    ("occurrenceDateTime", None),
    ("started", None),
)
_TZ_TAIL_RE = re.compile(r"(Z|[+-]\d{2}:?\d{2})$")


def _naive(value: Any) -> datetime | None:
    if not isinstance(value, str) or "T" not in value:
        return None
    try:
        return datetime.fromisoformat(_TZ_TAIL_RE.sub("", value))
    except ValueError:
        return None


def _clinical_time(resource: dict) -> datetime | None:
    for field, sub in _CLINICAL_TIME_FIELDS:
        value = resource.get(field)
        if sub is not None:
            value = value.get(sub) if isinstance(value, dict) else None
        parsed = _naive(value)
        if parsed is not None:
            return parsed
    return None


def _codes(resource: dict) -> set[str]:
    return {c.get("code") for c in (resource.get("type") or {}).get("coding") or [] if isinstance(c, dict)}


def _doc_type(resource: dict) -> str | None:
    """The LOINC document type of a Composition or DocumentReference. A Japanese record carries the Japanese
    document code of the same kind of document instead (``code_mapping_loinc.yaml``, Issue #4981)."""
    codes = _codes(resource)
    policy = load_loinc_policy("JP")
    assert policy is not None
    for code in (*ED_DOC_TYPE_LOINC, _IMAGING_REPORT_LOINC):
        japanese = policy.tables["document_codes"].get(code)
        if code in codes or (japanese is not None and japanese.code in codes):
            return code
    return None


def _study_start(report: dict, studies: dict[str, datetime | None]) -> datetime | None:
    """Start of the ImagingStudy an imaging-report Composition describes."""
    for section in report.get("section") or []:
        for ref in section.get("entry") or []:
            target = str(ref.get("reference", "")) if isinstance(ref, dict) else ""
            if target.startswith("ImagingStudy/") and target in studies:
                return studies[target]
    return None


def _ref(resource: dict) -> str:
    """The Encounter reference: ``context`` (MedicationAdministration),
    ``context.encounter[0]`` (DocumentReference), else ``encounter``."""
    for key in ("encounter", "context"):
        value = resource.get(key)
        if isinstance(value, dict) and "reference" in value:
            return str(value["reference"])
        if isinstance(value, dict) and value.get("encounter"):
            return str(value["encounter"][0].get("reference", ""))
    return ""


def _build_corpus(country: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[tuple[dict, Any]]:
    """(resource, ctx) for every resource a bundle builder emits for the scenarios."""
    built: list[tuple[dict, Any]] = []

    def capture(bundle_builder):
        @functools.wraps(bundle_builder)
        def wrapped(ctx):
            resources = bundle_builder(ctx)
            built.extend((r, ctx) for r in resources)
            return resources

        return wrapped

    monkeypatch.setattr(builder, "_BUNDLE_BUILDERS", [capture(b) for b in builder._BUNDLE_BUILDERS])
    scenarios = {s["id"]: s for s in runner.load_scenarios()}
    for sid in _SCENARIOS:
        dataset = runner._forced_dataset(scenarios[sid], country)
        runner._write_outputs(dataset, tmp_path / sid, country)
    return built


@pytest.mark.parametrize("country", ["US", "JP"])
def test_every_resource_of_a_via_ed_stay_is_on_its_attributed_encounter(country, tmp_path, monkeypatch):
    built = _build_corpus(country, tmp_path, monkeypatch)
    studies = {
        f"ImagingStudy/{r['id']}": _clinical_time(r) for r, _ in built if r.get("resourceType") == "ImagingStudy"
    }
    checked: dict[str, int] = {}
    on_bridge = 0
    for resource, ctx in built:
        att = ctx.encounter_attribution
        assert isinstance(att, EncounterAttribution)
        if att.imp_id is None or att.bridge_id is None:
            continue
        ref = _ref(resource)
        stay = {f"Encounter/{resolve_encounter_id(e)}": e for e in (att.imp_id, att.bridge_id)}
        if ref not in stay:
            continue  # attached to another encounter of the record
        rtype = resource["resourceType"]
        doc_type = _doc_type(resource)
        if rtype in _TIME_ROUTED_TYPES:
            at = _clinical_time(resource)
        elif rtype == "Composition" and doc_type == _IMAGING_REPORT_LOINC:
            at = _study_start(resource, studies)
        elif rtype in ("Composition", "DocumentReference"):
            at = None
        else:
            continue  # not routed: its builder chooses the encounter
        expected = att.encounter_for(rtype, at, doc_type)
        assert stay[ref] == expected, (rtype, resource.get("id"), at, doc_type)
        checked[rtype] = checked.get(rtype, 0) + 1
        on_bridge += expected == att.bridge_id
    assert on_bridge > 0
    assert _TIME_ROUTED_TYPES <= set(checked), sorted(_TIME_ROUTED_TYPES - set(checked))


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
