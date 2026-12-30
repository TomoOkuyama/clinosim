"""Inpatient hyperkalemia (high potassium) response: a potassium result at or above the treatment
threshold holds ACE inhibitors, angiotensin receptor blockers and potassium-sparing diuretics,
holds digoxin while the potassium stays high, and places the country's treatment order set
(calcium, insulin with dextrose, a potassium binder). It sets the held doses and treatment orders
of generated stays.

A resulted potassium at or above ``treat_threshold_mmol_l``
(``reference_data/hyperkalemia_response.yaml``) starts a hold on every drug in
``hold_classes`` (ACE inhibitors, ARBs, potassium-sparing diuretics) for the
rest of the stay, holds the drugs in ``hold_while_high_classes`` (digoxin)
while the potassium stays at or above the threshold, and places the country's
treatment order set (calcium, insulin, the dextrose given with it, a potassium
binder) as one-time doses. A dose of a ``hold_classes`` drug is held to
discharge, so its reason stays the potassium that started the hold (Issue
#4764); a ``hold_while_high_classes`` dose's reason is the latest potassium
resulted before it (Issue #3232). A potassium supplement (potassium chloride)
is held while the latest potassium before the dose is at or above the lower
``potassium_supplement_hold`` level and until a first potassium has resulted
(Issue #4758), so the stay's hold state exists from the first potassium result,
whatever its value.

Pure functions of the lab results — no randomness, so a stay whose potassium
never reaches the threshold is unchanged. ``respond_to_hyperkalemia`` is the
inpatient day's response after the day's results (Issue #4140): the daily loop
calls it and applies the returned hold, last day and orders to the stay.

See Issue #2981.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

from clinosim.codes.drugs import drug_classes, get_drug
from clinosim.countries import country_code
from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count
from clinosim.locale.i18n import t
from clinosim.modules._shared import sanitize_id_token
from clinosim.modules.drug_safety._hyperkalemia_thresholds import TREATMENT_ORDER_DELAY_MINUTES
from clinosim.modules.drug_safety._models import HyperkalemiaResponseFile
from clinosim.modules.observation.hemolysis_redraw import is_hemolyzed
from clinosim.types.encounter import Order, OrderResult, OrderStatus, OrderType
from clinosim.types.patient import PatientProfile

_RULES_YAML = Path(__file__).resolve().parent / "reference_data" / "hyperkalemia_response.yaml"

POTASSIUM_LAB = "K"
"""Canonical lab name of serum potassium (``observation`` lab catalog)."""


@cache
def load_hyperkalemia_rules() -> HyperkalemiaResponseFile:
    """The validated hyperkalemia response rules."""
    return HyperkalemiaResponseFile.model_validate(load_data_yaml(_RULES_YAML))


def holds_for_hyperkalemia(drug: str) -> bool:
    """True when the drug (catalog id, name or order string) is held for
    hyperkalemia — it belongs to one of ``hold_classes``."""
    return bool(set(drug_classes(drug)) & set(load_hyperkalemia_rules().hold_classes))


def holds_while_hyperkalemic(drug: str) -> bool:
    """True when the drug is held only while the potassium is at or above the
    threshold — it belongs to one of ``hold_while_high_classes`` (Issue #3232)."""
    return bool(set(drug_classes(drug)) & set(load_hyperkalemia_rules().hold_while_high_classes))


def holds_potassium_supplement(drug: str) -> bool:
    """True when the drug is a potassium supplement held while the potassium
    is high — it belongs to one of ``potassium_supplement_hold.classes``
    (Issue #4758)."""
    return bool(set(drug_classes(drug)) & set(load_hyperkalemia_rules().potassium_supplement_hold.classes))


def holds_potassium_raising(drug: str) -> bool:
    """True when the drug raises potassium and is left off a discharge
    prescription or renewal while the potassium is high — it belongs to one of
    ``potassium_raising_hold.classes`` (co-trimoxazole, Issue #5262)."""
    return bool(set(drug_classes(drug)) & set(load_hyperkalemia_rules().potassium_raising_hold.classes))


def holds_outpatient_renewal(drug: str, potassium: float | None) -> bool:
    """True when an outpatient renewal or a discharge prescription leaves
    ``drug`` out for the latest potassium. Two rules, both read from
    ``hyperkalemia_response.yaml``: the potassium is at or above the treatment
    threshold and the drug is held for hyperkalemia (``hold_classes``, Issue
    #4759) — the inpatient rule's threshold and classes; or the potassium is at
    or above the lower ``potassium_raising_hold`` level and the drug raises
    potassium (co-trimoxazole, Issue #5262). ``None`` (no potassium on record)
    holds nothing."""
    if potassium is None:
        return False
    rules = load_hyperkalemia_rules()
    if potassium >= rules.treat_threshold_mmol_l and holds_for_hyperkalemia(drug):
        return True
    return potassium >= rules.potassium_raising_hold.hold_at_or_above_mmol_l and holds_potassium_raising(drug)


def note_potassium(patient: PatientProfile, results: Iterable[OrderResult]) -> None:
    """Record the latest non-hemolyzed potassium of an outpatient visit on the
    patient's visit ledger (Issue #4759), when it is later than the one on
    record, for the next visit's renewal. No draws."""
    history = potassium_history(results)
    if not history:
        return
    ledger = patient.visit_ledger
    if ledger.last_potassium is None or history[-1][0] >= ledger.last_potassium[0]:
        ledger.last_potassium = history[-1]


def note_discharge_potassium(
    patient: PatientProfile, results: Iterable[OrderResult], discharge_datetime: datetime | None
) -> float | None:
    """Note the stay's last potassium on the patient's visit ledger at discharge
    (Issue #4873), so the first outpatient renewal after the admission reads it,
    and return it (mmol/L) for the discharge prescription. The last potassium is
    the latest non-hemolyzed result at or before ``discharge_datetime`` (every result
    when ``None``); ``None`` and no ledger change when there is none. No draws."""
    stay = [r for r in results if discharge_datetime is None or r.result_datetime <= discharge_datetime]
    history = potassium_history(stay)
    if not history:
        return None
    note_potassium(patient, stay)
    return history[-1][1]


def potassium_at(patient: PatientProfile, results: Iterable[OrderResult], at: datetime) -> float | None:
    """The potassium an outpatient prescription written at ``at`` reads (Issue
    #4873): the latest non-hemolyzed potassium resulted at or before ``at``
    among ``results`` (the visit's own labs), else the one on the patient's
    visit ledger (earlier visits, and the last potassium of an admission
    noted at discharge). ``None`` when there is none. No draws."""
    own = [entry for entry in potassium_history(results) if entry[0] <= at]
    if own:
        return own[-1][1]
    last = patient.visit_ledger.last_potassium
    return last[1] if last is not None and last[0] <= at else None


def potassium_resulted_at(results: Iterable[OrderResult]) -> datetime | None:
    """When the latest non-hemolyzed potassium of ``results`` is resulted
    (Issue #4873): the earliest time a prescription can read it."""
    history = potassium_history(results)
    return history[-1][0] if history else None


def is_potassium_recheck_due(patient: PatientProfile) -> bool:
    """True when the next outpatient visit leaves a current medication out for
    the patient's last potassium (Issue #4759), so that visit rechecks the
    potassium: the renewal resumes once a result falls below the threshold."""
    last = patient.visit_ledger.last_potassium
    return last is not None and any(
        holds_outpatient_renewal(med.drug_name, last[1]) for med in patient.current_medications if med.drug_name
    )


def _reason(value: float) -> str:
    """The MAR hold reason — the potassium value, written the same way in
    both languages (a lab abbreviation and a unit)."""
    return f"K {value:.1f} mmol/L"


@dataclass(frozen=True)
class PotassiumHold:
    """A hyperkalemia hold: doses scheduled at or after ``since`` are held.
    ``since`` is ``None`` while no potassium has reached the treatment
    threshold: the state then only carries ``history`` for the potassium
    supplement hold (Issue #4758).

    ``history`` (Issue #3232): the stay's potassium results ``(resulted at,
    value)`` in time order, so a dose held only while the potassium is high (and
    a potassium supplement) is judged and explained by the latest potassium
    before it; empty, the triggering value stands in."""

    hold_start: datetime | None
    value: float
    history: tuple[tuple[datetime, float], ...] = ()

    @property
    def reason(self) -> str:
        """The hold reason of the triggering result."""
        return _reason(self.value)

    def latest_at(self, at: datetime) -> float:
        """The latest potassium resulted at or before ``at`` (the triggering
        value when ``history`` has none)."""
        latest = self.value
        for when, value in self.history:
            if when > at:
                break
            latest = value
        return latest

    def reason_at(self, at: datetime) -> str:
        """The hold reason of a ``hold_while_high_classes`` dose scheduled at ``at``:
        the latest potassium (a ``hold_classes`` dose states :attr:`reason`)."""
        return _reason(self.latest_at(at))

    def is_high_at(self, at: datetime) -> bool:
        """True when the latest potassium at ``at`` is at or above the
        threshold (a ``hold_while_high_classes`` drug is held)."""
        return self.holds_from(at) and self.latest_at(at) >= load_hyperkalemia_rules().treat_threshold_mmol_l

    def holds_from(self, at: datetime) -> bool:
        """True when ``at`` is at or after the first potassium at or above the
        treatment threshold (a ``hold_classes`` drug is held)."""
        return self.hold_start is not None and at >= self.hold_start

    def supplement_reason_at(self, at: datetime) -> str | None:
        """The hold reason of a potassium supplement dose scheduled at ``at``
        (Issue #4758): the latest potassium resulted at or before ``at`` when it
        is at or above the supplement hold level, the awaiting-result reason
        when none has resulted yet, ``None`` (given) otherwise."""
        rule = load_hyperkalemia_rules().potassium_supplement_hold
        latest: float | None = None
        for when, value in self.history:
            if when > at:
                break
            latest = value
        if latest is None:
            return rule.awaiting_result_reason
        return _reason(latest) if latest >= rule.hold_at_or_above_mmol_l else None


def hold_supplement_doses_after_late_results(mars: Iterable[Any], hold: PotassiumHold | None) -> int:
    """Hold the given potassium supplement doses that a potassium resulted
    before them now stops (Issue #4783). A lab drawn later in a hospital day
    is resulted with the next day's results, after that day's doses were
    charted; once its result is in ``hold.history``, a dose scheduled after it
    is judged again with :meth:`PotassiumHold.supplement_reason_at`. A refused
    dose or one held for another reason is left as it is. Returns the number
    of doses held. Draws nothing."""
    if hold is None or not hold.history:
        return 0
    first_result = hold.history[0][0]
    held = 0
    for mar in mars:
        if mar.status != "given" or mar.scheduled_datetime < first_result:
            continue
        if not holds_potassium_supplement(mar.drug_name):
            continue
        reason = hold.supplement_reason_at(mar.scheduled_datetime)
        if reason is None:
            continue
        count("mar_hold.potassium.late_result")
        mar.status, mar.hold_reason, mar.actual_datetime = "held", reason, None
        held += 1
    return held


def potassium_history(results: Iterable[OrderResult]) -> tuple[tuple[datetime, float], ...]:
    """Every numeric, non-hemolyzed potassium result ``(resulted at, value)``
    in time order (a hemolyzed specimen reads falsely high, Issue #3452)."""
    return tuple(
        sorted(
            (r.result_datetime, float(r.value))
            for r in results
            if r.lab_name == POTASSIUM_LAB and isinstance(r.value, (int, float)) and not is_hemolyzed(r.flag)
        )
    )


def potassium_hold_from_results(results: Iterable[OrderResult]) -> PotassiumHold | None:
    """The hold the earliest potassium result at or above the threshold
    starts, or ``None`` when no result reaches it. A hemolyzed result is
    skipped: it reads falsely high and is repeated instead (Issue #3452)."""
    threshold = load_hyperkalemia_rules().treat_threshold_mmol_l
    hits: list[tuple[datetime, float]] = []
    for r in results:
        if r.lab_name != POTASSIUM_LAB or not isinstance(r.value, (int, float)) or is_hemolyzed(r.flag):
            continue
        if float(r.value) >= threshold:
            hits.append((r.result_datetime, float(r.value)))
    if not hits:
        return None
    since, value = min(hits)
    return PotassiumHold(hold_start=since, value=value)


def hyperkalemia_treatment_orders(
    hold: PotassiumHold,
    *,
    patient_id: str,
    encounter_id: str,
    country: str,
    day: int,
    ordered_by: str = "",
    continuing: bool = False,
    parse_dose: Callable[[str], Mapping[str, Any]] | None = None,
) -> list[Order]:
    """The country's hyperkalemia order set for a potassium result: one-time
    doses ordered shortly after the result. ``continuing`` — the potassium was
    already at or above the threshold the day before: only the ``ongoing``
    entries (the potassium binder) are ordered again; calcium, insulin and
    the dextrose given with the insulin are given at the start of an episode.

    ``parse_dose`` (Issue #3232): the order dose parser (the order module's
    ``parse_dose_string``), applied to the entry's ``dose`` so a drug name
    that carries a strength ("Dextrose 50%") is not read as the dose."""
    assert hold.hold_start is not None  # the order set answers a result at or above the threshold
    ordered = (hold.hold_start + timedelta(minutes=TREATMENT_ORDER_DELAY_MINUTES)).replace(second=0, microsecond=0)
    value = f"{hold.value:.1f}"
    orders: list[Order] = []
    for entry in load_hyperkalemia_rules().treatment.get(country_code(country), []):
        if continuing and not entry.ongoing:
            continue
        drug = get_drug(entry.drug_id)
        assert drug is not None  # validated at load
        parsed = parse_dose(entry.dose) if parse_dose is not None else {}
        orders.append(
            Order(
                order_id=f"ORD-{encounter_id}-HYPERK-D{day}-{sanitize_id_token(entry.drug_id, 12)}",
                encounter_id=encounter_id,
                patient_id=patient_id,
                order_type=OrderType.MEDICATION,
                display_name=f"{drug.names['en']} {entry.dose}",
                urgency="stat",
                clinical_intent=t("order_intent.hyperkalemia_treatment", "en", value=value),
                clinical_intent_ja=t("order_intent.hyperkalemia_treatment", "ja", value=value),
                ordered_datetime=ordered,
                ordered_by=ordered_by,
                status=OrderStatus.PLACED,
                frequency="once",
                frequency_per_day=1,
                single_dose=True,
                dose_text_en=entry.dose_text.en,
                dose_text_ja=entry.dose_text.ja,
                dose_quantity=parsed.get("dose_quantity"),
                dose_unit=parsed.get("dose_unit") or "",
                route=parsed.get("route") or "",
            )
        )
    return orders


@dataclass(frozen=True)
class HyperkalemiaResponse:
    """What the day's hyperkalemia response changed (Issue #4140): the stay's
    hold (``None`` while no potassium has reached the threshold), the last day
    with a potassium at or above the threshold, and the orders placed today."""

    hold: PotassiumHold | None
    last_day: int | None
    orders: tuple[Order, ...] = ()


def respond_to_hyperkalemia(
    results: Sequence[OrderResult],
    day_results: Sequence[OrderResult],
    *,
    hold: PotassiumHold | None,
    last_day: int | None,
    day: int,
    patient_id: str,
    encounter_id: str,
    country: str,
    ordered_by: str,
    parse_dose: Callable[[str], Mapping[str, Any]] | None = None,
) -> HyperkalemiaResponse:
    """The inpatient day's hyperkalemia response (Issues #2981, #3232, #4140, #4758).

    A potassium in ``day_results`` (the results of loop day ``day``) at or
    above the treatment threshold starts the stay's hold — kept for the rest of
    the stay — and places the order set (calcium, insulin, the dextrose given
    with it, a potassium binder); only the binder is ordered again while the
    potassium stays high on consecutive days (``last_day == day - 1``). The
    hold carries every potassium in ``results`` (the stay's results so far), so
    each dose is judged (digoxin, a potassium supplement) and explained by the
    latest one. The hold state exists from the stay's first response (``since``
    ``None`` until a potassium reaches the threshold), so a potassium
    supplement waits for a first potassium and follows each result (Issue
    #4758). ``hold`` and ``last_day`` are the stay's values before today; the
    returned response holds the new values. No draws: a stay whose potassium
    stays below the threshold places no order and holds no ``hold_classes``
    drug."""
    today = potassium_hold_from_results(day_results)
    history = potassium_history(results)
    if hold is None:
        hold = PotassiumHold(hold_start=None, value=history[-1][1] if history else 0.0, history=history)
    else:
        hold = replace(hold, history=history)
    if today is None:
        return HyperkalemiaResponse(hold=hold, last_day=last_day)
    continuing = last_day == day - 1
    if hold.hold_start is None:
        hold = replace(today, history=history)
    count("response.hyperkalemia.order_set")
    orders = hyperkalemia_treatment_orders(
        today,
        patient_id=patient_id,
        encounter_id=encounter_id,
        country=country,
        day=day,
        ordered_by=ordered_by,
        continuing=continuing,
        parse_dose=parse_dose,
    )
    return HyperkalemiaResponse(hold=hold, last_day=day, orders=tuple(orders))
