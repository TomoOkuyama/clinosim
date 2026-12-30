"""Issue #4302: the pulmonary embolism of a vertebral compression fracture's
``sudden_deterioration`` course is anticoagulated like the complication.

The archetype started a bare heparin order whose dose was an instruction ("Start
anticoagulation per PE protocol (IV drip)" in Japan) or a bolus read as a rate
("80U/kg IV bolus then 18U/kg/h IV drip" in the US): no oral agent followed and
the discharge prescription had no anticoagulant. The archetype day now names the
complication treatment (``complication_treatment``), which the complication
handlers execute: the heparin bolus and infusion, the oral agent after the
lead-in, and the oral anticoagulant at discharge.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from clinosim.datafiles import load_data_yaml
from clinosim.modules.clinical_course.complication_actions import (
    complication_discharge_specs,
    load_complication_action_rules,
)
from clinosim.modules.clinical_course.complication_handlers import run_complication_handlers
from clinosim.modules.clinical_course.complication_handlers.context import ComplicationActionEvent
from clinosim.modules.disease.localization import archetype_start_entries
from clinosim.modules.disease.protocol import DiseaseProtocol, load_disease_protocol
from clinosim.simulator import daily_loop as dl
from clinosim.types.encounter import OrderType
from tests.unit.simulator.test_complication_treatment_3864 import (  # noqa: F401
    ADMIT,
    _run,
    _stay,
    _weight,
)

pytestmark = pytest.mark.unit

_DAY = 2
_DISEASES = Path(__file__).resolve().parents[3] / "clinosim" / "modules" / "disease" / "reference_data"


@pytest.fixture(autouse=True)
def _no_administrations(monkeypatch):
    """The orders are what is asserted; the charting (which needs a staff roster) is skipped."""
    monkeypatch.setattr(dl, "generate_mar", lambda *a, **k: [])


def _pe_day() -> dict:
    protocol = load_disease_protocol("vertebral_compression_fracture")
    return protocol.course_archetypes["sudden_deterioration"]["treatment_modifications"][f"day_{_DAY}"]


def _fracture_stay(country: str):
    stay = _stay(country)
    stay.disease_id = "vertebral_compression_fracture"
    stay.protocol = load_disease_protocol("vertebral_compression_fracture")
    return stay


def _meds(run) -> list:
    return [o for o in run.orders if o.order_type == OrderType.MEDICATION]


def _shape(orders) -> list[tuple]:
    return [
        (o.order_id, o.display_name, o.dose_quantity, o.dose_unit, o.route, o.frequency, o.administration_start)
        for o in orders
    ]


@pytest.mark.parametrize("country", ["japan", "us"])
def test_the_archetype_embolism_starts_no_bare_heparin(country: str) -> None:
    assert archetype_start_entries(_pe_day(), country) == []


def test_the_archetype_embolism_gets_heparin_then_the_oral_agent_in_japan() -> None:
    stay, run = _fracture_stay("japan"), _run(creatinine=0.8)
    dl._start_archetype_treatments(stay, run, _DAY, _pe_day())
    bolus, infusion, oral = _meds(run)
    assert (bolus.drug_id, bolus.single_dose, bolus.dose_quantity, bolus.dose_unit) == ("heparin", True, 80.0, "U/kg")
    assert (infusion.drug_id, infusion.dose_quantity, infusion.dose_unit) == ("heparin", 18.0, "U/kg/h")
    assert infusion.order_id == f"{bolus.order_id}-INFUSION"
    assert (oral.drug_id, oral.route, oral.dose_quantity, oral.dose_unit) == ("edoxaban", "PO", 60.0, "mg")
    # The oral agent starts after the five-day lead-in (the infusion stops then).
    assert oral.administration_start is not None and oral.administration_start >= ADMIT + timedelta(days=_DAY + 5)
    assert not any("protocol" in o.display_name.lower() for o in _meds(run))
    (spec,) = complication_discharge_specs(run.orders, "japan")
    assert spec["drug_id"] == "edoxaban"


def test_the_archetype_embolism_gets_the_protocols_oral_agent_in_the_us() -> None:
    stay, run = _fracture_stay("us"), _run(creatinine=0.8)
    dl._start_archetype_treatments(stay, run, _DAY, _pe_day())
    oral, _later = _meds(run)  # Issue #4899: the 20 mg phase is an order of its own
    assert (oral.drug_id, oral.route, oral.dose_quantity, oral.dose_unit) == ("rivaroxaban", "PO", 15.0, "mg")
    (spec,) = complication_discharge_specs(run.orders, "us")
    assert spec["drug_id"] == "rivaroxaban"


@pytest.mark.parametrize("country", ["japan", "us"])
def test_the_archetype_embolism_places_the_orders_of_the_complication_treatment(country: str) -> None:
    stay, run = _fracture_stay(country), _run(creatinine=0.8)
    dl._start_archetype_treatments(stay, run, _DAY, _pe_day())
    comp_stay, comp_run = _fracture_stay(country), _run(creatinine=0.8)
    onset = (ADMIT + timedelta(days=_DAY)).replace(hour=12, minute=0)
    run_complication_handlers(
        ComplicationActionEvent(
            entry={"name": "pulmonary_embolism", "actions": ["start_anticoagulation"]}, onset_datetime=onset, day=_DAY
        ),
        dl._StayComplicationActions(comp_stay, comp_run, _DAY),
    )
    assert _shape(_meds(run)) == _shape(_meds(comp_run)) != []


def _complication_treatments() -> list[tuple[str, str, str, dict]]:
    return [
        (path.stem, arch_name, day, mod["complication_treatment"])
        for path in sorted(_DISEASES.glob("*.yaml"))
        for arch_name, arch in (load_data_yaml(path).get("course_archetypes") or {}).items()
        for day, mod in ((arch or {}).get("treatment_modifications") or {}).items()
        if isinstance(mod, dict) and "complication_treatment" in mod
    ]


def test_every_complication_treatment_names_executed_treatment_actions() -> None:
    executed = set(load_complication_action_rules().treatment_actions)
    blocks = _complication_treatments()
    assert ("vertebral_compression_fracture", "sudden_deterioration", "day_2") in {b[:3] for b in blocks}
    for disease, arch_name, day, block in blocks:
        assert set(block["actions"]) <= executed, f"{disease}/{arch_name}/{day}: {block['actions']}"


def test_a_complication_treatment_without_actions_fails_at_load() -> None:
    data = load_disease_protocol("vertebral_compression_fracture").model_dump()
    day = data["course_archetypes"]["sudden_deterioration"]["treatment_modifications"][f"day_{_DAY}"]
    day["complication_treatment"] = {"complication": "pulmonary_embolism", "actions": []}
    with pytest.raises(ValueError, match="complication_treatment"):
        DiseaseProtocol(**data)


def test_a_complication_treatment_naming_an_unexecuted_action_is_not_run() -> None:
    stay, run = _fracture_stay("japan"), _run(creatinine=0.8)
    mod = {"complication_treatment": {"complication": "pulmonary_embolism", "actions": ["start_anticoagulant"]}}
    with pytest.raises(ValueError, match="start_anticoagulant"):
        dl._start_archetype_treatments(stay, run, _DAY, mod)


def test_the_orders_are_charted_by_the_days_record_only(monkeypatch) -> None:
    """The archetype step runs before the day's medication record, which charts every placed
    order; the treatment step charting them too would record the first doses twice."""
    calls: list[int] = []
    monkeypatch.setattr(dl, "generate_mar", lambda *a, **k: calls.append(1) or [])
    stay, run = _fracture_stay("japan"), _run(creatinine=0.8)
    dl._start_archetype_treatments(stay, run, _DAY, _pe_day())
    assert len(_meds(run)) == 3 and calls == []
