"""Issue #4397: a FOLFOX cycle gives its drugs in the order and for the times the
US oxaliplatin label states (oxaliplatin and leucovorin together over 120
minutes in separate bags, then the fluorouracil bolus over 2-4 minutes, then
the infusion), and a chemotherapy visit's administration Procedure and the
visit itself cover every administration given in the clinic (the 22-hour
fluorouracil pump, which runs on at home, is covered from its connection)."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timedelta

import pytest

from clinosim import determinism
from clinosim.locale.loader import load_chemo_regimens
from clinosim.modules.output.fhir_r4.lib.dosage import resolve_iv_infusion_default
from clinosim.modules.output.fhir_r4.medications.medications import _build_medication_admin
from clinosim.modules.staff.engine import StaffRoster
from clinosim.simulator.outpatient import _simulate_outpatient_visit
from clinosim.simulator.phases._healthcare_calendar import chemo_visit_spec
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit

_VISIT = datetime(2026, 2, 10, 10, 0)
# The chronic condition a regimen is given for (``chemo_regimens.yaml`` ``by_chronic_condition``).
_CHRONIC = {
    "FOLFOX": "C18",
    "CarboPem": "C34",
    "Trastuzumab_q3w": "C50",
    "LHRH_q28d": "C61",
    "GemNabP": "C25",
    "BCG_intravesical": "C67",
}


def _visit(regimen: str, country: str):
    patient = PatientProfile(patient_id="POP-000001", sex="M", age=64, height_cm=170.0, weight_kg=70.0)
    rec = _simulate_outpatient_visit(
        patient=patient,
        visit_type="chemo_visit",
        visit_date=_VISIT,
        roster=StaffRoster(),
        rng=determinism.default_rng(42),
        chronic_code=_CHRONIC[regimen],
        followup_spec=chemo_visit_spec(f"chemo_regimens:{regimen}", 1),
        country=country,
    )
    return patient, rec


def _periods(rec, country: str) -> list[tuple[str, datetime, datetime, bool]]:
    """(drug, start, end, runs on at home) of each administration as FHIR states it."""
    orders = {o.order_id: o for o in rec.orders}
    out = []
    for i, mar in enumerate(rec.medication_administrations):
        order = orders[mar.order_id]
        ma = _build_medication_admin(
            asdict(mar),
            order.patient_id,
            i,
            country,
            encounter_id=order.encounter_id,
            parent_order=asdict(order),
            encounter_type="outpatient",
        )
        if "effectivePeriod" in ma:
            start = datetime.fromisoformat(str(ma["effectivePeriod"]["start"]))
            end = datetime.fromisoformat(str(ma["effectivePeriod"]["end"]))
        else:
            start = end = datetime.fromisoformat(str(ma["effectiveDateTime"]))
        out.append((mar.drug_name, start.replace(tzinfo=None), end.replace(tzinfo=None), bool(order.single_dose)))
    return out


@pytest.mark.parametrize(
    ("name", "drug_id", "minutes"),
    [("Oxaliplatin", "oxaliplatin", 120), ("Leucovorin", "leucovorin", 120), ("Fluorouracil", "fluorouracil", 3)],
)
def test_the_folfox_drugs_find_their_infusion_time_by_catalog_id(name: str, drug_id: str, minutes: int) -> None:
    from clinosim.modules.output.fhir_r4.lib.dosage import iv_administration_minutes

    entry = resolve_iv_infusion_default(name, drug_id)
    assert entry is not None and entry.get("mode") == "bolus" and entry.get("duration_minutes") == minutes
    assert iv_administration_minutes(name, route="IV", drug_id=drug_id, frequency="once") == minutes


def test_every_folfox_drug_has_an_entry_keyed_by_its_catalog_id() -> None:
    from clinosim.locale.loader import load_iv_infusion_defaults

    drugs = load_iv_infusion_defaults()["drugs"]
    folfox = load_chemo_regimens()["regimens"]["FOLFOX"]["cycle_orders"]
    assert {str(e["drug_id"]) for e in folfox} <= set(drugs)
    # The entry no catalog id reaches is gone.
    assert "5-fluorouracil" not in drugs


@pytest.mark.parametrize("country", ["US", "JP"])
def test_folfox_follows_the_label_order(country: str) -> None:
    _, rec = _visit("FOLFOX", country)
    periods = _periods(rec, country)
    [(_, ox_start, ox_end, _)] = [p for p in periods if p[0] == "Oxaliplatin"]
    [(_, lv_start, lv_end, _)] = [p for p in periods if p[0] == "Leucovorin"]
    [(_, bolus_start, bolus_end, _), (_, pump_start, pump_end, home)] = [p for p in periods if p[0] == "Fluorouracil"]
    # Oxaliplatin and leucovorin at the same time, each over 120 minutes.
    assert ox_start == lv_start
    assert ox_end - ox_start == lv_end - lv_start == timedelta(minutes=120)
    # Then the bolus over 2-4 minutes, then the 22-hour infusion.
    assert bolus_start == max(ox_end, lv_end)
    assert timedelta(minutes=2) <= bolus_end - bolus_start <= timedelta(minutes=4)
    assert pump_start == bolus_end and home
    assert pump_end - pump_start == timedelta(hours=22)


@pytest.mark.parametrize("country", ["US", "JP"])
@pytest.mark.parametrize("regimen", sorted(_CHRONIC))
def test_the_procedure_and_the_visit_cover_the_administrations_in_the_clinic(regimen: str, country: str) -> None:
    _, rec = _visit(regimen, country)
    [proc] = [p for p in rec.procedures if "CHEMO" in p.procedure_id]
    [enc] = rec.encounters
    periods = _periods(rec, country)
    assert periods
    for drug, start, end, home in periods:
        in_clinic_end = start if home else end
        assert proc.start_datetime <= start, (drug, proc.start_datetime, start)
        assert in_clinic_end <= proc.end_datetime, (drug, in_clinic_end, proc.end_datetime)
        assert in_clinic_end <= enc.discharge_datetime, (drug, in_clinic_end, enc.discharge_datetime)
    assert proc.end_datetime <= enc.discharge_datetime


def test_the_procedure_falls_back_to_its_configured_length_without_a_timed_administration() -> None:
    # A bladder instillation has no IV infusion time: the Procedure keeps its 30 minutes.
    _, rec = _visit("BCG_intravesical", "US")
    [proc] = [p for p in rec.procedures if "CHEMO" in p.procedure_id]
    assert proc.end_datetime - proc.start_datetime == timedelta(minutes=30)


def test_every_starts_value_is_known() -> None:
    from clinosim.simulator.outpatient_oncology import _STARTS

    for name, regimen in (load_chemo_regimens().get("regimens") or {}).items():
        for i, entry in enumerate(regimen.get("cycle_orders") or []):
            starts = entry.get("starts")
            assert starts is None or starts in _STARTS, (name, i, starts)
            # Nothing to start with or after for the first entry.
            assert not (starts and i == 0), (name, starts)
