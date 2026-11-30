"""The order builders set the ED encounter and the ED requester (Issue #4234).

A MedicationRequest or ServiceRequest of the ED phase of a stay admitted through
the emergency department is on the ED bridge Encounter and is requested by the
stay's ED physician (Issue #3888). The builders of the orders set both through
``attributed_order`` before ``_finalize_resource`` runs, so the Practitioner
display fill names the ED physician as it names every other Practitioner
reference of the export.

The corpus test runs forced via-ED stays of the refactoring corpus
(``tests/refactor_corpus/scenarios/``) through the FHIR export and checks the
written NDJSON: the ED-phase orders name the ED physician with the display the
other references to that Practitioner carry, and no Practitioner is referenced
both with and without a display.
"""

from __future__ import annotations

import importlib.util
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from clinosim.modules.output.fhir_r4.encounters.encounter import resolve_encounter_id
from clinosim.modules.output.fhir_r4.labs.service_request import _build_imaging_sr, _build_standalone_sr
from clinosim.modules.output.fhir_r4.lib.ed_reattribution import EncounterAttribution, attributed_order
from clinosim.modules.output.fhir_r4.medications.medications import (
    _build_discharge_medication_request,
    _build_medication_request,
)
from clinosim.modules.triage.engine import admitted_ed_stay

pytestmark = pytest.mark.unit

_RUNNER = Path(__file__).resolve().parents[2] / "refactor_corpus" / "run_corpus.py"
_spec = importlib.util.spec_from_file_location("refactor_corpus_runner_4234", _RUNNER)
assert _spec is not None and _spec.loader is not None
runner = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(runner)

# Via-ED stays with ED-phase medication, laboratory and imaging orders.
_SCENARIOS = ("anticoagulation_pe", "triple_antithrombotic_acute_mi")

_IMP = "ENC-POP-000001-111"
_ADM = "2026-03-24T10:37:00"
_ATTENDING = "DR-IM-0001"
_ED_DOC = "DR-EM-0003"
_IMP_REF = f"Encounter/{resolve_encounter_id(_IMP)}"
_ED_REF = f"Encounter/{resolve_encounter_id(f'{_IMP}-ED')}"


def _attribution(ed_physician_id: str = _ED_DOC, admit_source: str = "emd") -> EncounterAttribution:
    return EncounterAttribution.of_record(
        {
            "encounters": [
                {
                    "encounter_id": _IMP,
                    "admit_source": admit_source,
                    "admission_datetime": _ADM,
                    "attending_physician_id": _ATTENDING,
                    "ed_physician_id": ed_physician_id,
                }
            ]
        }
    )


def _in_window() -> str:
    return (datetime.fromisoformat(_ADM) - admitted_ed_stay() / 2).isoformat()


_AFTER_ADMISSION = "2026-03-24T11:00:00"


def _order(order_type: str, at: str, ordered_by: str = _ATTENDING) -> dict[str, Any]:
    return {
        "order_id": f"ORD-{_IMP}-{order_type}-1",
        "order_type": order_type,
        "patient_id": "POP-000001",
        "encounter_id": _IMP,
        "ordered_datetime": at,
        "ordered_by": ordered_by,
        "display_name": {"medication": "Aspirin", "lab": "CRP", "imaging": "Chest X-ray"}[order_type],
        "status": "completed",
    }


def _medication_request(at: str, att: EncounterAttribution | None, ordered_by: str = _ATTENDING) -> dict:
    return _build_medication_request(_order("medication", at, ordered_by), "POP-000001", "US", attribution=att)


def _lab_request(at: str, att: EncounterAttribution | None, ordered_by: str = _ATTENDING) -> dict:
    return _build_standalone_sr(_order("lab", at, ordered_by), "en", "us", attribution=att)


def _imaging_request(at: str, att: EncounterAttribution | None, ordered_by: str = _ATTENDING) -> dict:
    return _build_imaging_sr(_order("imaging", at, ordered_by), "en", "us", attribution=att)


def _discharge_request(at: str, att: EncounterAttribution | None, ordered_by: str = _ATTENDING) -> dict:
    item = {"drug_name": "Aspirin", "dose": "81 mg", "route": "oral", "duration_days": 30}
    return _build_discharge_medication_request(
        item, "POP-000001", "US", _IMP, "inpatient", 1, at, prescriber_id=ordered_by, attribution=att
    )


_BUILDERS = {
    "MedicationRequest": _medication_request,
    "lab ServiceRequest": _lab_request,
    "imaging ServiceRequest": _imaging_request,
    "discharge MedicationRequest": _discharge_request,
}


def _mirror(resource: dict) -> Any:
    """The element that repeats the requester: recorder (MR) or performer (SR)."""
    return resource["recorder"] if resource["resourceType"] == "MedicationRequest" else resource["performer"][0]


@pytest.mark.parametrize("kind", sorted(_BUILDERS))
def test_an_ed_phase_order_is_on_the_bridge_requested_by_the_ed_physician(kind):
    resource = _BUILDERS[kind](_in_window(), _attribution())
    ed = {"reference": f"Practitioner/{_ED_DOC}"}
    assert resource["encounter"]["reference"] == _ED_REF
    assert resource["requester"] == ed
    assert _mirror(resource) == ed


@pytest.mark.parametrize("kind", sorted(_BUILDERS))
def test_an_order_after_admission_keeps_the_inpatient_encounter_and_its_requester(kind):
    resource = _BUILDERS[kind](_AFTER_ADMISSION, _attribution())
    attending = {"reference": f"Practitioner/{_ATTENDING}"}
    assert resource["encounter"]["reference"] == _IMP_REF
    assert resource["requester"] == attending
    assert _mirror(resource) == attending


@pytest.mark.parametrize("kind", sorted(_BUILDERS))
def test_without_an_ed_physician_or_a_requester_only_the_encounter_moves(kind):
    attending = {"reference": f"Practitioner/{_ATTENDING}"}
    resource = _BUILDERS[kind](_in_window(), _attribution(ed_physician_id=""))
    assert resource["encounter"]["reference"] == _ED_REF
    assert resource["requester"] == attending
    resource = _BUILDERS[kind](_in_window(), _attribution(), ordered_by="")
    assert resource["encounter"]["reference"] == _ED_REF
    assert "requester" not in resource
    assert "recorder" not in resource
    if resource["resourceType"] == "ServiceRequest":
        assert resource["performer"] == [{"reference": "Organization/hospital-main"}]


@pytest.mark.parametrize("kind", sorted(_BUILDERS))
def test_a_direct_admission_or_no_attribution_leaves_the_order_alone(kind):
    attending = {"reference": f"Practitioner/{_ATTENDING}"}
    for att in (_attribution(admit_source="outp"), None):
        resource = _BUILDERS[kind](_in_window(), att)
        assert resource["encounter"]["reference"] == _IMP_REF
        assert resource["requester"] == attending


def test_attributed_order():
    att = _attribution()
    assert attributed_order(att, _IMP, "ServiceRequest", _in_window(), _ATTENDING) == (f"{_IMP}-ED", _ED_DOC)
    assert attributed_order(att, _IMP, "ServiceRequest", _ADM, _ATTENDING) == (_IMP, _ATTENDING)
    assert attributed_order(att, _IMP, "ServiceRequest", _in_window(), "") == (f"{_IMP}-ED", "")
    assert attributed_order(att, "ENC-OTHER", "ServiceRequest", _in_window(), _ATTENDING) == ("ENC-OTHER", _ATTENDING)
    assert attributed_order(None, _IMP, "ServiceRequest", _in_window(), _ATTENDING) == (_IMP, _ATTENDING)
    assert att.ed_physician_id == _ED_DOC
    assert _attribution(admit_source="outp").ed_physician_id == ""  # not via the ED


def _practitioner_refs(node: Any, out: list[dict]) -> None:
    if isinstance(node, dict):
        if str(node.get("reference", "")).startswith("Practitioner/"):
            out.append(node)
        for value in node.values():
            _practitioner_refs(value, out)
    elif isinstance(node, list):
        for value in node:
            _practitioner_refs(value, out)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_ed_phase_orders_name_the_ed_physician_with_its_display(country, tmp_path):
    scenarios = {s["id"]: s for s in runner.load_scenarios()}
    resources: list[dict] = []
    ed_doctor_of_bridge: dict[str, str] = {}
    for sid in _SCENARIOS:
        dataset = runner._forced_dataset(scenarios[sid], country)
        # A forced run assigns no ED physician (its roster has no emergency
        # physicians): name a roster physician other than the attending, as
        # the triage enricher does for a simulated via-ED stay.
        physicians = [m.staff_id for m in dataset.hospital_roster if str(m.staff_id).startswith("DR-")]
        for record in dataset.patients:
            enc = record.encounters[0]
            if str(getattr(enc.admit_source, "value", enc.admit_source)).lower() == "emd":
                enc.ed_physician_id = next(p for p in physicians if p != enc.attending_physician_id)
                bridge = f"Encounter/{resolve_encounter_id(f'{enc.encounter_id}-ED')}"
                ed_doctor_of_bridge[bridge] = enc.ed_physician_id
        runner._write_outputs(dataset, tmp_path / sid, country)
        for path in sorted((tmp_path / sid).rglob("*.ndjson")):
            resources.extend(json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line)
    assert ed_doctor_of_bridge

    displays: dict[str, set[str]] = defaultdict(set)
    refs: list[dict] = []
    for resource in resources:
        _practitioner_refs(resource, refs)
    for ref in refs:
        displays[ref["reference"]].add(str(ref.get("display") or ""))
    # A Practitioner is named the same way by every reference to it.
    assert {k: v for k, v in displays.items() if len(v) > 1} == {}

    ed_orders: dict[str, int] = defaultdict(int)
    for resource in resources:
        if resource.get("resourceType") not in ("MedicationRequest", "ServiceRequest"):
            continue
        ed_doc = ed_doctor_of_bridge.get(str((resource.get("encounter") or {}).get("reference", "")))
        if ed_doc is None or "requester" not in resource:
            continue
        requester = resource["requester"]
        assert requester["reference"] == f"Practitioner/{ed_doc}", resource["id"]
        assert requester.get("display"), resource["id"]
        assert _mirror(resource) == requester, resource["id"]
        ed_orders[resource["resourceType"]] += 1
    assert ed_orders["MedicationRequest"] > 0 and ed_orders["ServiceRequest"] > 0, dict(ed_orders)
