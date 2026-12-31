"""Issue #4437: every drug of an IV chemotherapy regimen has its own infusion time
(none falls back to the generic 30-minute default), a label-ordered sequence is
stated by ``starts`` (pemetrexed then carboplatin, nab-paclitaxel then
gemcitabine), and no two drugs of a visit overlap unless a label says "at the
same time"."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timedelta

import pytest

from clinosim import determinism
from clinosim.locale.loader import (
    chemo_orders_of_day,
    chemo_regimen_days,
    load_chemo_regimens,
    load_iv_infusion_defaults,
)
from clinosim.modules.output.fhir_r4.lib.dosage import iv_administration_minutes, resolve_iv_infusion_default
from clinosim.modules.output.fhir_r4.medications.medications import _build_medication_admin
from clinosim.modules.staff.engine import StaffRoster
from clinosim.simulator.outpatient import _simulate_outpatient_visit
from clinosim.simulator.phases._healthcare_calendar import chemo_visit_spec
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit

_CHRONIC = {"FOLFOX": "C18", "CarboPem": "C34", "Trastuzumab_q3w": "C50", "GemNabP": "C25"}


def _iv_entries() -> list[tuple[str, int, dict]]:
    out = []
    for name, regimen in (load_chemo_regimens().get("regimens") or {}).items():
        if regimen.get("administration", "iv") != "iv":
            continue
        # The entries of each cycle day (Issue #4620); the first of a day has nothing to follow.
        for day in chemo_regimen_days(regimen):
            out.extend((name, i, e) for i, e in enumerate(chemo_orders_of_day(regimen, day)))
    return out


def test_every_iv_regimen_drug_resolves_to_its_own_table_entry() -> None:
    default = load_iv_infusion_defaults()["default"]
    for name, i, entry in _iv_entries():
        display = str(entry.get("drug_name") or entry["drug_id"])
        resolved = resolve_iv_infusion_default(display, str(entry.get("drug_id") or ""))
        assert resolved is not None and resolved is not default, (name, i, display)


@pytest.mark.parametrize(
    ("display", "drug_id", "minutes"),
    [("Trastuzumab", "trastuzumab", 30), ("Gemcitabine", "gemcitabine", 30), ("Nab-paclitaxel", "", 30)],
)
def test_the_added_drugs_have_the_label_time(display: str, drug_id: str, minutes: int) -> None:
    assert iv_administration_minutes(display, route="IV", drug_id=drug_id, frequency="once") == minutes


def test_nab_paclitaxel_is_not_paclitaxel() -> None:
    nab = resolve_iv_infusion_default("Nab-paclitaxel", "")
    plain = resolve_iv_infusion_default("Paclitaxel", "paclitaxel")
    assert nab is not plain and plain is not None and plain["duration_minutes"] == 180


def test_an_iv_regimen_states_starts_after_its_first_entry() -> None:
    for name, i, entry in _iv_entries():
        if i > 0:
            assert entry.get("starts"), (name, i, entry)


def _visit(regimen: str, country: str):
    patient = PatientProfile(patient_id="POP-000001", sex="M", age=64, height_cm=170.0, weight_kg=70.0)
    return _simulate_outpatient_visit(
        patient=patient,
        visit_type="chemo_visit",
        visit_date=datetime(2026, 2, 10, 10, 0),
        roster=StaffRoster(),
        rng=determinism.default_rng(42),
        chronic_code=_CHRONIC[regimen],
        followup_spec=chemo_visit_spec(f"chemo_regimens:{regimen}", 1),
        country=country,
    )


def _periods(rec, country: str) -> dict[str, tuple[datetime, datetime]]:
    orders = {o.order_id: o for o in rec.orders}
    out = {}
    for i, mar in enumerate(rec.medication_administrations):
        order = orders[mar.order_id]
        if "-CHEMO-A" in mar.order_id:
            continue  # the antiemetic premedication (Issue #4878), not an antineoplastic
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
            start = datetime.fromisoformat(str(ma["effectiveDateTime"]))
            end = start + timedelta(minutes=iv_administration_minutes(mar.drug_name, route=mar.route, drug_id=""))
        out[mar.drug_name] = (start.replace(tzinfo=None), end.replace(tzinfo=None))
    return out


@pytest.mark.parametrize("country", ["US", "JP"])
def test_carbopem_gives_pemetrexed_then_carboplatin(country: str) -> None:
    p = _periods(_visit("CarboPem", country), country)
    assert p["Pemetrexed"][1] <= p["Carboplatin"][0]
    assert p["Pemetrexed"][1] - p["Pemetrexed"][0] == timedelta(minutes=10)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_gemnabp_gives_gemcitabine_after_nab_paclitaxel(country: str) -> None:
    p = _periods(_visit("GemNabP", country), country)
    assert p["Nab-paclitaxel"][1] <= p["Gemcitabine"][0]
    assert p["Gemcitabine"][1] - p["Gemcitabine"][0] == timedelta(minutes=30)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_no_two_clinic_drugs_overlap_except_the_label_pair(country: str) -> None:
    for regimen in _CHRONIC:
        rec = _visit(regimen, country)
        orders = {o.order_id: o for o in rec.orders}
        spans = []
        for mar in rec.medication_administrations:
            if "-CHEMO-A" in mar.order_id:
                continue  # the antiemetic premedication (Issue #4878), not an antineoplastic
            order = orders[mar.order_id]
            start = mar.actual_datetime
            minutes = 0.0 if order.single_dose else (iv_administration_minutes(mar.drug_name, route=mar.route) or 0)
            spans.append((mar.drug_name, start, start + timedelta(minutes=minutes)))
        for a in range(len(spans)):
            for b in range(a + 1, len(spans)):
                (na, sa, ea), (nb, sb, eb) = spans[a], spans[b]
                if {na, nb} == {"Oxaliplatin", "Leucovorin"}:  # label: "at the same time in separate bags"
                    continue
                assert ea <= sb or eb <= sa, (regimen, na, nb)
