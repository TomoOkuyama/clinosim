"""Oncology steps of an outpatient visit: the chemotherapy cycle and radiation therapy.

Moved verbatim out of ``outpatient.py`` (the visit driver), which calls
:func:`chemo_cycle` and :func:`radiation_therapy` after the sedation step.
No other reader exists, so they live beside the driver rather than in a module.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np

from clinosim import determinism
from clinosim.codes.procedures import country_procedure_code
from clinosim.fired_counters import count
from clinosim.locale.free_text import localize_dose_text
from clinosim.locale.i18n import t
from clinosim.locale.loader import chemo_premedication, load_chronic_followup
from clinosim.modules.order.chemo_count_dose import (
    CountDose,
    carried_level,
    decide_count_dose,
    has_any_delay,
    rulesets_for,
    visit_counts,
    with_carried_level,
)
from clinosim.modules.order.engine import enrich_medication_order
from clinosim.modules.physiology.chemo_myelosuppression import MarrowSuppression, marrow_suppression
from clinosim.modules.staff.engine import StaffRoster, assign_staff
from clinosim.simulator._parameters import load_outpatient_visit
from clinosim.types.encounter import Encounter, MedicationAdministration, Order, OrderResult, OrderStatus, OrderType
from clinosim.types.patient import PatientProfile


def radiation_therapy_code(country: str) -> str:
    """Billing code of an external-beam radiation-therapy session for ``country``
    (``_radiation_therapy`` in ``chronic_followup.yaml``; Issue #2200)."""

    cfg = load_chronic_followup().get("_radiation_therapy") or {}
    return str(country_procedure_code(country, {"k-codes": cfg.get("jp_code"), "cpt": cfg.get("us_code")}) or "")


def _calvert_amount(
    patient: PatientProfile,
    auc: float,
    encounter: Encounter,
    visit_date: datetime,
    at: datetime,
    country: str,
    lab_results: Sequence[OrderResult],
) -> tuple[float, str] | None:
    """``(mg, "mg")`` of a target-AUC dose (carboplatin "AUC5") given at ``at``:
    the Calvert dose for the Cockcroft-Gault clearance from the visit's
    creatinine (Issue #4292). ``None`` when no clearance can be estimated (no
    creatinine resulted, a minor). Draws no randomness."""
    from clinosim.modules.order.absolute_dose import calvert_dose
    from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext, creatinine_clearance

    crcl = creatinine_clearance(patient, encounter.encounter_id, visit_date, at, RenalDoseContext(lab_results, country))
    if crcl is None:
        count("outpatient.chemo_cycle.calvert_dose.no_clearance")
        return None
    count("outpatient.chemo_cycle.calvert_dose")
    return calvert_dose(auc, crcl), "mg"


def visit_marrow_suppression(
    patient: PatientProfile, spec: dict, year: int, rng: np.random.Generator
) -> MarrowSuppression | None:
    """The marrow suppression of a chemotherapy visit's blood count (Issue #4687): the visit's cycle
    day of its regimen's ``myelosuppression_profile``, for the patient's sensitivity of the course
    (two standard-normal scores drawn from ``rng`` at the course's first visit and noted on the
    patient's ledger). ``None`` for a visit of a regimen without a profile."""
    regimen = spec.get("chemo_regimen") or {}
    profile = str(regimen.get("myelosuppression_profile") or "")
    if not profile:
        return None
    ledger = patient.visit_ledger.chemo_marrow_scores
    key = (str(spec.get("chemo_regimen_name") or ""), year)
    if key not in ledger:
        ledger[key] = (float(determinism.normal(rng)), float(determinism.normal(rng)))
    count("outpatient.chemo_cycle.marrow_suppression")
    return marrow_suppression(
        profile,
        int(spec.get("chemo_cycle") or 1),
        int(spec.get("chemo_day") or 1),
        ledger[key],
        int(spec.get("chemo_waited_days") or 0),
    )


def _count_decisions(
    patient: PatientProfile, spec: dict, country: str, lab_results: Sequence[OrderResult], year: int
) -> tuple[dict[str, tuple[dict, CountDose]], dict]:
    """The dose decision of each ruleset of the visit's regimen ``count_dose_rule`` (Issue #4665),
    by ruleset name, judged on the counts the visit resulted and on the Day-8 band of the cycle
    (Day 15); each ruleset's band is noted on the patient for the later days. A dose level the
    patient's earlier cycles of the course left carries into this cycle, and the level given is
    noted for the next (Issue #4689). A Day-1 count that delays one ruleset's drugs delays them
    all, and the patient's ledger notes the delay for the calendar to queue the re-check.
    ``({}, {})`` for a regimen whose dose does not follow the count. Draws no randomness."""
    rule = (spec.get("chemo_regimen") or {}).get("count_dose_rule") or {}
    if not rule:
        return {}, {}
    cycle, day = int(spec.get("chemo_cycle") or 0), int(spec.get("chemo_day") or 1)
    counts = visit_counts(rule, lab_results)
    ledger = patient.visit_ledger
    regimen = str(spec.get("chemo_regimen_name") or "")
    decisions: dict[str, tuple[dict, CountDose]] = {}
    for ruleset in rulesets_for(rule, country):
        name = str(ruleset["name"])
        decision = decide_count_dose(
            ruleset, day, counts, ledger.chemo_count_bands.get((regimen, year, name, cycle, 8))
        )
        ledger.chemo_count_bands[(regimen, year, name, cycle, day)] = decision.band
        decisions[name] = (ruleset, decision)
    delayed = day == 1 and has_any_delay({n: d for n, (_, d) in decisions.items()})
    ledger.chemo_day1_delayed = delayed
    for name, (ruleset, decision) in list(decisions.items()):
        if delayed:
            decision = CountDose("", None, "delay")
        else:
            earlier = {
                c: v for (r, y, n, c), v in ledger.chemo_dose_levels.items() if (r, y, n) == (regimen, year, name)
            }
            carry = carried_level(earlier, cycle)
            decision = with_carried_level(decision, carry, ruleset)
            if decision.level is not None:
                ledger.chemo_dose_levels[(regimen, year, name, cycle)] = decision.level
                if carry:
                    count("outpatient.chemo_cycle.count_dose.level_carried")
        decisions[name] = (ruleset, decision)
    return decisions, rule


def _timed_infusion(order: Order, start: datetime, hours: float) -> None:
    """Make ``order`` one infusion that runs ``hours`` from ``start`` (Issue
    #4348, FOLFOX's 22-hour fluorouracil through an ambulatory pump): a one-time
    order given from ``start`` until ``start + hours``, when it ends. The pump
    is connected during the visit, so the administration is charted at its
    start, within the visit; the infusion runs on after the visit ends. Draws
    no randomness."""
    order.single_dose = True
    order.administration_start = start
    order.administration_end = start + timedelta(hours=hours)
    order.end_datetime = order.administration_end
    count("outpatient.chemo_cycle.timed_infusion")


# ``starts`` of a regimen's cycle entry (``chemo_regimens.yaml``, Issue #4397).
_STARTS = ("with_previous", "after_previous")


@dataclass
class _DosingSchedule:
    """When each drug of a chemotherapy visit is given and when the last one
    given in the clinic has run (Issue #4397). An entry with ``starts:
    with_previous`` starts with the previous drug (a separate bag),
    ``after_previous`` when every earlier drug has run; any other starts 5
    minutes per entry after dosing begins. A drug runs for the IV infusion
    time its administration is charted with (``iv_administration_minutes``);
    an infusion its order times (the 22-hour fluorouracil pump) runs on at home
    and is in the clinic only at its start. Draws no randomness."""

    dosing_start: datetime
    previous_start: datetime | None = None
    clinic_end: datetime | None = None
    timed: bool = False

    def start_of(self, drug: dict, index: int) -> datetime:
        starts = str(drug.get("starts") or "")
        if starts and starts not in _STARTS:
            raise ValueError(f"chemo_regimens.yaml: unknown starts {starts!r} (expected one of {_STARTS})")
        if starts == "with_previous" and self.previous_start is not None:
            count("outpatient.chemo_cycle.starts_with_previous")
            return self.previous_start
        if starts == "after_previous" and self.clinic_end is not None:
            count("outpatient.chemo_cycle.starts_after_previous")
            return self.clinic_end
        return self.dosing_start + timedelta(minutes=index * 5)  # stagger 5-min per drug

    def given(self, mar: MedicationAdministration, order: Order) -> None:
        """Record ``mar`` (of ``order``) as given at its time."""
        from clinosim.modules.output.fhir_r4.lib.dosage import iv_administration_minutes

        start = mar.actual_datetime or mar.scheduled_datetime
        end = start
        if not order.single_dose:
            minutes = iv_administration_minutes(
                mar.drug_name, route=mar.route, drug_id=mar.drug_id, frequency=order.frequency, dose_text=mar.dose
            )
            if minutes is not None:
                end = start + timedelta(minutes=minutes)
                self.timed = True
        self.previous_start = start
        self.clinic_end = end if self.clinic_end is None else max(self.clinic_end, end)

    def procedure_end(self, fallback_end: datetime) -> datetime:
        """End of the visit's administration Procedure: when the last drug given
        in the clinic has run; the configured length (``fallback_end``) when no
        drug has an infusion time, never before the last drug is started."""
        if self.clinic_end is None:
            return fallback_end
        if self.timed:
            count("outpatient.chemo_cycle.procedure_from_administrations")
            return self.clinic_end
        return max(fallback_end, self.clinic_end)


def _antiemetic_premedication(
    patient: PatientProfile,
    entries: list[dict],
    encounter: Encounter,
    visit_date: datetime,
    given_at: datetime,
    nurse_id: str,
    oral_at_home: bool,
) -> tuple[list[Order], list[MedicationAdministration]]:
    """The antiemetic premedication orders and administrations of a chemotherapy visit (Issue #4878).

    ``entries`` are the drugs ``chemo_premedication`` gives for the regimen's emetic risk and
    country; each is given at ``given_at``, the start of the administration, before the
    antineoplastic drugs. An oral regimen's premedication is dispensed with it, so it has an
    order and no administration. Draws no randomness."""
    from clinosim.codes.drugs import resolve_drug

    orders: list[Order] = []
    mars: list[MedicationAdministration] = []
    for i, entry in enumerate(entries):
        rec = resolve_drug(str(entry["drug_id"]))
        name = rec.names.get("en", "") or ""
        name_ja = rec.names.get("ja", "") or name
        dose = str(entry["dose"])
        route = str(entry.get("route") or "IV")
        order_id = f"ORD-{encounter.encounter_id}-CHEMO-A{i:02d}"
        order = Order(
            order_id=order_id,
            encounter_id=encounter.encounter_id,
            patient_id=patient.patient_id,
            order_type=OrderType.MEDICATION,
            display_name=name,
            urgency="routine",
            clinical_intent=t("encounter_intent.chemo_antiemetic_premedication", "en", drug=name, dose=dose).strip(),
            clinical_intent_ja=t(
                "encounter_intent.chemo_antiemetic_premedication",
                "ja",
                drug=name_ja,
                dose=localize_dose_text(dose, "ja"),
            ).strip(),
            ordered_datetime=visit_date + timedelta(minutes=load_outpatient_visit().lab_order_offset_minutes),
            ordered_by=encounter.attending_physician_id,
            status=OrderStatus.RESULTED,
            dose_text_en=dose,
            dose_text_ja=localize_dose_text(dose, "ja"),
            route=route,
            frequency="once",
            frequency_per_day=1,
            duration_days=1,
        )
        enrich_medication_order(order, dose_str=dose)
        orders.append(order)
        count("outpatient.chemo_cycle.antiemetic_premedication")
        if oral_at_home:
            continue
        mars.append(
            MedicationAdministration(
                order_id=order_id,
                drug_name=name,
                scheduled_datetime=given_at,
                actual_datetime=given_at,
                status="given",
                dose=dose,
                route=route,
                administered_by=nurse_id,
            )
        )
    return orders, mars


def chemo_cycle(
    patient: PatientProfile,
    spec: dict,
    visit_type: str,
    encounter: Encounter,
    visit_date: datetime,
    country: str,
    department_id: str,
    roster: StaffRoster,
    rng: np.random.Generator,
    opd_nurse_id: str,
    *,
    lab_results: Sequence[OrderResult] = (),
) -> tuple[list, list[Order], list]:
    """The chemo visit's procedure, per-cycle drug orders and administrations.
    ``lab_results`` are the visit's results; a target-AUC dose reads its
    creatinine (Issue #4292)."""
    visit_values = load_outpatient_visit()
    procedures_list: list = []
    orders: list[Order] = []

    # Issue #957 Tier-3-A: chemotherapy administration Procedure emit +
    # per-cycle drug MedicationRequest (Order) + MedicationAdministration
    # for chemo_visit encounters. Fires unconditionally (every chemo cycle
    # visit administers chemo). Uses the JP/US billing code from
    # ``chemo_regimens.yaml::procedure`` block for the Procedure resource;
    # the per-cycle drugs come from ``chemo_regimens.yaml::regimens.<name>
    # .cycle_orders`` (Day-1 IV agents).
    chemo_mars: list = []
    if visit_type == "chemo_visit" and spec.get("chemo_regimen"):
        count("outpatient.chemo_cycle.given")
        from clinosim.types.procedure import ProcedureRecord

        # Issue #3568: the administration procedure follows the regimen's route
        # (``chemo_regimens.yaml`` ``administration``); an oral regimen has none,
        # the patient takes the drug at home.
        _chemo_proc = spec.get("chemo_procedure") or {}
        _chemo_start = visit_date + timedelta(minutes=visit_values.lab_order_offset_minutes)
        _pretreatment = spec.get("pretreatment") or {}
        if _pretreatment.get("result_minutes"):
            # Dosing waits for the pre-treatment blood count.
            _chemo_start = visit_date + timedelta(
                minutes=float(_pretreatment["result_minutes"])
                + float(_pretreatment.get("dosing_after_result_minutes") or 0)
            )
        # Issue #4878: the antiemetic premedication is given when the administration starts and
        # the antineoplastic drugs ``lead_minutes`` after it (orders only for an oral regimen).
        _chemo_regimen = spec.get("chemo_regimen") or {}
        _pre_entries, _pre_lead = chemo_premedication(_chemo_regimen, int(spec.get("chemo_day") or 1), country)
        _schedule = _DosingSchedule(_chemo_start + timedelta(minutes=_pre_lead if _pre_entries else 0))
        if _chemo_proc:
            _chemo_code_jp = str(_chemo_proc.get("jp_code") or "")
            _chemo_code_us = str(_chemo_proc.get("us_code") or "")
            # Issue #4397: the configured length is the fallback; the Procedure
            # is sized from the drugs given in the clinic below.
            _chemo_dur_min = int(_chemo_proc.get("duration_minutes") or 60)
            _chemo_code = country_procedure_code(country, {"k-codes": _chemo_code_jp, "cpt": _chemo_code_us})
            procedures_list.append(
                ProcedureRecord(
                    procedure_id=f"PROC-{patient.patient_id}-CHEMO-{encounter.encounter_id[:8]}",
                    patient_id=patient.patient_id,
                    encounter_id=encounter.encounter_id,
                    procedure_type=str(_chemo_proc.get("procedure_type") or "chemotherapy_administration"),
                    procedure_code=_chemo_code,
                    procedure_code_jp=_chemo_code_jp,
                    procedure_code_us=_chemo_code_us,
                    start_datetime=_chemo_start,
                    end_datetime=_chemo_start + timedelta(minutes=_chemo_dur_min),
                    duration_minutes=_chemo_dur_min,
                    primary_surgeon_id=encounter.attending_physician_id,
                    anesthesia_type=str(_chemo_proc.get("anesthesia") or ""),
                )
            )

        # Per-cycle drug Order (MedicationRequest) + MedicationAdministration.
        # Each drug on the regimen's ``cycle_orders`` list produces one Order
        # (order_type=MEDICATION) and one MedicationAdministration record
        # tied to the same encounter. The nurse assignment mirrors the
        # inpatient MAR path (medication_administration / department).
        chemo_admin_nurse = assign_staff("medication_administration", department_id, roster, rng).get(
            "administering_nurse", opd_nurse_id
        )
        _cycle_orders = spec.get("chemo_regimen", {}).get("cycle_orders") or []
        _count_dose, _count_rule = _count_decisions(patient, spec, country, lab_results, visit_date.year)
        _clinic_doses = 0
        _oral_at_home = spec.get("chemo_regimen", {}).get("administration") == "oral"
        for _i, _drug in enumerate(_cycle_orders):
            if not isinstance(_drug, dict):
                continue
            # META #1804 Phase 2.c: prefer catalog resolve_drug when the
            # cycle order carries drug_id; fall back to legacy drug /
            # drug_ja fields for entries not yet migrated
            # (Nab-paclitaxel SBD-formulation, BCG non-RXNORM-IN).
            _drug_id = str(_drug.get("drug_id") or "")
            if _drug_id:
                from clinosim.codes.drugs import resolve_drug

                _rec = resolve_drug(_drug_id)
                _drug_name = _rec.names.get("en", "") or ""
                _drug_ja = _rec.names.get("ja", "") or _drug_name
            else:
                from clinosim.codes.drugs import drug_display

                _drug_name = str(_drug.get("drug_name") or "")
                _drug_ja = drug_display(_drug_name, "ja") or _drug_name
            if not _drug_name:
                continue
            # Issue #4348: a country whose product states the dose in mg has its
            # own dose (BCG: one 80 mg vial of the JP product).
            _dose = str((_drug.get("locale_dose") or {}).get(country.upper()) or _drug.get("dose") or "")
            _route = str(_drug.get("route") or "IV")
            # Issue #4665: the dose follows the blood count of the day (label dose levels).
            _drug_key = str(_drug.get("drug_id") or _drug.get("drug_name") or "")
            _governing = next(((r, d) for r, d in _count_dose.values() if _drug_key in r["drugs"]), None)
            _decision = _governing[1] if _governing else None
            if _governing and _governing[1].level:
                _dose = str(_governing[0]["dose_levels"][_governing[1].level].get(_drug_key) or _dose)
                count("outpatient.chemo_cycle.count_dose.reduced")
            _order_id = f"ORD-{encounter.encounter_id}-CHEMO-M{_i:02d}"
            _admin_time = _schedule.start_of(_drug, _i)
            _order = Order(
                order_id=_order_id,
                encounter_id=encounter.encounter_id,
                patient_id=patient.patient_id,
                order_type=OrderType.MEDICATION,
                display_name=_drug_name,
                urgency="routine",
                clinical_intent=t("encounter_intent.chemo_cycle", "en", drug=_drug_name, dose=_dose).strip(),
                clinical_intent_ja=t(
                    "encounter_intent.chemo_cycle",
                    "ja",
                    drug=_drug_ja or _drug_name,
                    dose=localize_dose_text(_dose, "ja"),
                ).strip(),
                ordered_datetime=visit_date + timedelta(minutes=visit_values.lab_order_offset_minutes),
                ordered_by=encounter.attending_physician_id,
                status=OrderStatus.RESULTED,
                dose_text_en=_dose,
                # Issue #3107: the dose text in Japanese wording.
                dose_text_ja=localize_dose_text(_dose, "ja"),
                route=_route,
                frequency="once",
                frequency_per_day=1,
                duration_days=1,
            )
            # Issue #1331: also populate structured dose_quantity /
            # dose_unit from the ``chemo_regimens.yaml`` dose string
            # (e.g. "85mg/m2" → 85 + "mg/m2", "1 vial" → 1 vial). A target AUC
            # ("AUC5") is not parsed; it is given as the Calvert dose below.
            # The FHIR emit path picks up ``doseQuantity`` from these fields
            # via ``clinosim.codes.ucum.ucum_quantity``.
            enrich_medication_order(_order, dose_str=_dose)
            if _drug.get("infusion_hours"):
                _timed_infusion(_order, _admin_time, float(_drug["infusion_hours"]))
            orders.append(_order)
            # Issue #2750: the administration records the absolute amount given
            # (per-m² dose x body surface area); the order keeps the prescribed dose.
            from clinosim.modules.order.absolute_dose import absolute_dose, target_auc

            _given = absolute_dose(
                _order.dose_quantity, _order.dose_unit, patient.height_cm, patient.weight_kg, text=_dose
            )
            # Issue #4292: a target AUC (carboplatin "AUC5") is given as the
            # Calvert dose in mg; the order states that amount as its dose and
            # keeps the prescribed target as its text.
            _auc = target_auc(_dose)
            if _auc is not None:
                _given = _calvert_amount(patient, _auc, encounter, visit_date, _admin_time, country, lab_results)
                if _given is not None:
                    _order.dose_quantity, _order.dose_unit = _given
            if _decision is not None and _decision.level is None:
                # The blood count of the day holds the dose: the order stands, the administration
                # is charted as held with its reason, and nothing is given.
                count(f"outpatient.chemo_cycle.count_dose.{_decision.reason}")
                chemo_mars.append(
                    MedicationAdministration(
                        order_id=_order_id,
                        drug_name=_drug_name,
                        scheduled_datetime=_admin_time,
                        actual_datetime=None,
                        status="held",
                        dose=f"{_given[0]:g}{_given[1]}" if _given else _dose,
                        route=_route,
                        administered_by=chemo_admin_nurse,
                        hold_reason=str(_count_rule["hold_reason"][_decision.reason]),
                    )
                )
                continue
            _clinic_doses += 1
            if _oral_at_home:
                # An oral regimen is dispensed at the visit and taken at home:
                # the order is the record, there is no administration to chart.
                continue
            chemo_mars.append(
                MedicationAdministration(
                    order_id=_order_id,
                    drug_name=_drug_name,
                    scheduled_datetime=_admin_time,
                    actual_datetime=_admin_time,
                    status="given",
                    dose=f"{_given[0]:g}{_given[1]}" if _given else _dose,
                    route=_route,
                    administered_by=chemo_admin_nurse,
                )
            )
            _schedule.given(chemo_mars[-1], _order)
        if _count_dose and not _clinic_doses:
            # Issue #4665: a visit where every dose is held has no administration to chart.
            procedures_list.clear()
        # Issue #4878: the antiemetic premedication of the regimen's emetic risk, given
        # before the first antineoplastic drug; a visit whose every dose is held gives none.
        if _clinic_doses:
            _pre_orders, _pre_mars = _antiemetic_premedication(
                patient, _pre_entries, encounter, visit_date, _chemo_start, chemo_admin_nurse, _oral_at_home
            )
            orders[:0] = _pre_orders
            chemo_mars[:0] = _pre_mars
        # Issue #4397: the administration Procedure covers the drugs given in the
        # clinic (the visit then lasts until it ends, ``extend_visit_to_procedures``).
        for _proc in procedures_list:
            _proc.end_datetime = _schedule.procedure_end(_proc.end_datetime)
            _proc.sync_duration()  # Issue #4438: the duration is the length of the period

    return procedures_list, orders, chemo_mars


def radiation_therapy(
    patient: PatientProfile,
    spec: dict,
    chronic_code: str,
    encounter: Encounter,
    visit_date: datetime,
    country: str,
    rng: np.random.Generator,
) -> list:
    """Return the radiation-therapy Procedure records of one cancer follow-up visit (an empty list when none is given).

    Only follow-up specs flagged `radiation_therapy_eligible` can fire. The visit gets a session with the probability
    `visit_probability` of the `_radiation_therapy` entry of the chronic follow-up YAML (default 0.4, a modelling choice
    that folds a course of about five sessions a week for five to seven weeks into a per-visit chance); the session
    lasts `duration_minutes` (default 20).
    """
    procedures_list: list = []

    # Issue #957 slice 3: radiation-therapy Procedure emit for cancer
    # follow-up encounters flagged ``radiation_therapy_eligible: true``.
    # Fires per chronic-followup visit, drawn from the visit's ``rng``.
    if chronic_code and spec.get("radiation_therapy_eligible"):
        from clinosim.types.procedure import ProcedureRecord

        # Fire on ~40 % of follow-up visits (approximate: active RT course
        # is a subset of the follow-up window, real cadence is 5x/week for
        # 5-7 weeks then off, folded into a per-visit probability here).
        _rt_cfg = load_chronic_followup().get("_radiation_therapy") or {}
        if rng.random() < float(_rt_cfg.get("visit_probability", 0.4)):
            count("outpatient.radiation_therapy.given")
            _rt_code = radiation_therapy_code(country)
            _rt_start = visit_date + timedelta(minutes=load_outpatient_visit().lab_order_offset_minutes)
            _rt_minutes = int(_rt_cfg.get("duration_minutes", 20))
            procedures_list.append(
                ProcedureRecord(
                    procedure_id=f"PROC-{patient.patient_id}-RT-{encounter.encounter_id[:8]}",
                    patient_id=patient.patient_id,
                    encounter_id=encounter.encounter_id,
                    procedure_type="radiation_therapy",
                    procedure_code=_rt_code,
                    procedure_code_jp=str(_rt_cfg.get("jp_code") or ""),
                    procedure_code_us=str(_rt_cfg.get("us_code") or ""),
                    start_datetime=_rt_start,
                    end_datetime=_rt_start + timedelta(minutes=_rt_minutes),
                    duration_minutes=_rt_minutes,
                    primary_surgeon_id=encounter.attending_physician_id,
                    anesthesia_type=str(_rt_cfg.get("anesthesia") or ""),
                )
            )

    return procedures_list
