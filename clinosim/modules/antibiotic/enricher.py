"""Antibiotic enricher: after the encounter is simulated, gives each hospital-acquired infection that
has begun by the snapshot date its empirical antibiotic regimen, as one order per drug plus the
daily administration records. It adds antibiotic MedicationRequests and administrations to the
generated output.

Antibiotic enricher.

Always-on (AD-55 near-essential clinical cascade Module). Consumes
extensions["hai"] written by the hai enricher. For each HAIEvent whose onset is on/before
the snapshot date (AD-32 future-onset skip), materializes the IDSA
empirical regimen as:
  - 1 Order(MEDICATION) per drug, appended to record.orders, so the
    existing fhir_r4/medications/medications.py builder emits MedicationRequest.
  - N MedicationAdministration per regimen, appended to
    record.medication_administrations, so the same builder emits MAR.
  - 1 AntibioticRegimen per drug, appended to
    record.extensions["antibiotic"], for consumption.

AD-32 future-onset skip rationale: inpatient.py:464-490 runs AD-32
HAI/microbiology truncation AFTER POST_ENCOUNTER stage completes. If
this enricher emits Order+MAR for a future-onset HAI event, the
truncation drops the HAI event but leaves the orphan Order — a CIF
data quality defect. The enricher pre-skips future-onset events.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from clinosim.fired_counters import count
from clinosim.modules._shared import get_attr_or_key as _get
from clinosim.modules._shared import get_or_create_container
from clinosim.modules._shared import set_attr_or_key as _set
from clinosim.modules.antibiotic import ANTIBIOTIC_DRUGS
from clinosim.modules.antibiotic._narrow_dose_defaults import (
    DEFAULT_NARROW_REGIMEN,
    NARROW_DOSE_DEFAULTS,
)
from clinosim.modules.antibiotic.engine import (
    ABX_ORDER_REQ_PREFIX,
    ABX_REGIMEN_ID_PREFIX,
    FREQ_PER_DAY,
    NarrowOutcome,
    _drug_slug,
    build_regimens,
    generate_mar_doses,
    load_narrow_ladder,
    narrow_duration_days,
    narrow_outcome,
    select_narrow_target,
)
from clinosim.modules.order.engine import parse_dose_string
from clinosim.modules.order.stop_marker import STOP_REASON_DE_ESCALATION, stop_order
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext, apply_renal_dose, keeps_first_dose
from clinosim.types.antibiotic import AntibioticRegimen
from clinosim.types.encounter import Order, OrderStatus, OrderType
from clinosim.types.hai import HAIEvent

_ORDER_HOUR = 8  # empirical = "AM round" same day as onset


_DEFAULT_SNAPSHOT_FALLBACK = "2099-12-31"


def _resolve_snapshot(cfg) -> datetime:
    """Return the simulation snapshot datetime (AD-32).

    guard against empty / malformed
    ``time_range``. Previously ``time_range=()`` would raise IndexError
    on ``[-1]``; now falls back to the hardcoded 2099-12-31 sentinel
    (matching the no-time_range default behaviour).
    """
    snap = _get(cfg, "snapshot_date", None)
    if isinstance(snap, datetime):
        return snap
    if isinstance(snap, date):
        # Issue #3045: a ``date`` snapshot (the perinatal path accepts both).
        return datetime.combine(snap, datetime.min.time())
    if snap:
        return datetime.fromisoformat(snap)
    time_range = _get(cfg, "time_range", None) or ()
    if isinstance(time_range, (list, tuple)) and time_range:
        end = time_range[-1]
    else:
        end = _DEFAULT_SNAPSHOT_FALLBACK
    try:
        return datetime.fromisoformat(end)
    except (TypeError, ValueError):
        return datetime.fromisoformat(_DEFAULT_SNAPSHOT_FALLBACK)


def enrich_antibiotic(ctx) -> None:
    """POST_ENCOUNTER stage entry point — see module docstring."""
    snapshot = _resolve_snapshot(ctx.config)
    snapshot_date = snapshot.date()
    roster = getattr(ctx, "roster", None)
    country = str(getattr(ctx.config, "country", "") or "US")
    for rec in ctx.records:
        ext = _get(rec, "extensions", {}) or {}
        hai_events: list[HAIEvent] = list(ext.get("hai", []) or [])
        if not hai_events:
            continue
        regimens_out = []
        for ev in hai_events:
            try:
                onset_date = datetime.fromisoformat(ev.onset_date).date()
            except (TypeError, ValueError):
                continue
            if onset_date > snapshot_date:
                # AD-32 defensive skip: future-onset HAI gets truncated
                # by inpatient.py:464-490 AFTER POST_ENCOUNTER. Pre-skip
                # here to prevent orphan Order/MAR.
                continue
            start_dt = datetime.fromisoformat(ev.onset_date).replace(hour=_ORDER_HOUR)
            for regimen in build_regimens(ev, start_datetime=start_dt):
                regimen.dose = _child_dose(rec, regimen.encounter_id, regimen.drug_key, regimen.dose, country)
                order_id = f"{ABX_ORDER_REQ_PREFIX}{regimen.regimen_id}"
                # Parse dose string to split quantity/unit
                dose_parsed = parse_dose_string(regimen.dose)
                order = Order(
                    order_id=order_id,
                    encounter_id=regimen.encounter_id,
                    patient_id=_get(_get(rec, "patient", None), "patient_id", ""),
                    order_type=OrderType.MEDICATION,
                    display_name=ANTIBIOTIC_DRUGS.get(regimen.drug_key, {}).get("name", regimen.drug_key),
                    ordered_datetime=regimen.start_datetime,
                    status=OrderStatus.ACCEPTED,
                    dose_quantity=dose_parsed.get("dose_quantity"),
                    dose_unit=dose_parsed.get("dose_unit", ""),
                    frequency=regimen.frequency,
                    frequency_per_day=FREQ_PER_DAY[regimen.frequency],
                    route=regimen.route,
                    duration_days=regimen.duration_days,
                    reason_condition=regimen.hai_event_id,
                    medication_intent=regimen.intent,
                )
                first_dose = _apply_renal_dose(order, regimen, rec, country)
                get_or_create_container(rec, "orders", list).append(order)
                # Issue #1312: cap the schedule at the encounter's discharge
                # so a 14-day Vancomycin regimen started 3 days before
                # discharge does not emit 11 doses past ``Encounter.period.end``.
                _enc_end = _lookup_encounter_end(rec, regimen.encounter_id)
                mars = generate_mar_doses(
                    regimen,
                    snapshot_datetime=snapshot,
                    order_id=order_id,
                    encounter_end_datetime=_enc_end,
                    first_dose=first_dose,
                )
                _set_giving_nurse(mars, rec, regimen.encounter_id, roster, order_id)
                get_or_create_container(rec, "medication_administrations", list).extend(mars)
                regimens_out.append(regimen)
        if regimens_out:
            ext = get_or_create_container(rec, "extensions", dict)
            get_or_create_container(ext, "antibiotic", list).extend(regimens_out)
        # narrow / de-escalation
        _apply_pass2(rec, snapshot, roster, country)


def _child_dose(record: Any, encounter_id: str, drug_key: str, dose: str, country: str) -> str:
    """``dose`` (an adult regimen's ``"1g"``) re-dosed for a minor by the
    weight charted at admission, with the inpatient pediatric dosing table
    (Issue #3082); unchanged for an adult."""
    from clinosim.modules.order.pediatric_dose import child_dosing, pediatric_dose_text

    patient = _get(record, "patient", None)
    admitted = _admission_time(record, encounter_id)
    if patient is None or admitted is None:
        return dose
    child = child_dosing(patient, encounter_id, admitted, country)
    count("order.child_dosing.antibiotic", when=child is not None)
    if child is None:
        return dose
    return pediatric_dose_text(drug_key, dose, child.age_months, child.weight_kg, child.country)


def _admission_time(record: Any, encounter_id: str) -> datetime | None:
    """The admission time of ``encounter_id`` in ``record``; ``None`` when the
    encounter or a readable admission time is missing."""
    enc = next(
        (e for e in _get(record, "encounters", []) or [] if str(_get(e, "encounter_id", "") or "") == encounter_id),
        None,
    )
    admitted = _get(enc, "admission_datetime", None) if enc is not None else None
    if not admitted:
        return None
    if isinstance(admitted, datetime):
        return admitted
    try:
        return datetime.fromisoformat(str(admitted))
    except (TypeError, ValueError):
        return None


def _apply_renal_dose(order: Order, regimen: AntibioticRegimen, record: Any, country: str) -> str | None:
    """Dose an HAI antibiotic ``order`` for the creatinine clearance at its
    first dose with the renal dose rule of the protocol antibiotics
    (``renal_antibiotic_dose.apply_renal_dose``, Issue #4019) and make
    ``regimen``, whose administrations are scheduled from it, follow the
    adjusted dose and interval. Returns the written dose when the label fixes
    the first dose apart from the adjusted regimen (``keeps_first_dose``),
    else ``None``. A no-op without an admission time or a clearance; a minor
    is dosed by weight instead (``creatinine_clearance`` gives none)."""
    admitted = _admission_time(record, order.encounter_id)
    patient = _get(record, "patient", None)
    if patient is None or admitted is None:
        return None
    written = regimen.dose
    context = RenalDoseContext(list(_get(record, "lab_results", []) or []), country)
    apply_renal_dose(order, patient, admitted, order.ordered_datetime, context)
    if not order.renal_dose_adjusted:
        return None
    order.clinical_intent = order.clinical_intent.strip()
    order.clinical_intent_ja = order.clinical_intent_ja.strip()
    regimen.dose = f"{order.dose_quantity:g}{order.dose_unit}"
    regimen.frequency = _frequency_token(order)
    return written if keeps_first_dose(order, country) else None


def _frequency_token(order: Order) -> str:
    """The ``FREQ_PER_DAY`` token of an adjusted order's interval (``q12h``)."""
    per_day = order.frequency_per_day
    token = f"q{24 // per_day}h" if per_day else ""
    if token not in FREQ_PER_DAY:
        raise ValueError(f"HAI antibiotic {order.display_name!r}: renal interval {order.frequency!r} is not daily")
    return token


def _set_giving_nurse(mars: list, record: Any, encounter_id: str, roster: Any, order_id: str) -> None:
    """Name the giving nurse on each dose: a nurse of the encounter's ward,
    picked stably by the order (no RNG), as for every order placed outside
    the daily loop (medication-lifecycle spec; Issue #2823)."""
    from clinosim.modules.order.placed_order_mar import stable_nurse

    enc = next(
        (e for e in _get(record, "encounters", []) or [] if str(_get(e, "encounter_id", "") or "") == encounter_id),
        None,
    )
    nurse = stable_nurse(
        roster,
        order_id,
        ward=str(_get(enc, "ward_id", "") or "") if enc is not None else "",
        department=str(_get(enc, "department_id", "") or "") if enc is not None else "",
    )
    for m in mars:
        m.administered_by = nurse


def _lookup_encounter_end(record, encounter_id: str) -> datetime | None:
    """Return ``discharge_datetime`` for ``encounter_id`` in this CIF record.

    Returns None when the encounter is not found or has no discharge
    datetime — callers pass ``None`` to ``generate_mar_doses`` to
    preserve the pre-#1312 uncapped behaviour (snapshot cap still
    applies). Issue #1312.
    """
    if not encounter_id:
        return None
    for enc in _get(record, "encounters", []) or []:
        if str(_get(enc, "encounter_id", "") or "") != encounter_id:
            continue
        raw = _get(enc, "discharge_datetime", None)
        if not raw:
            return None
        if isinstance(raw, datetime):
            return raw
        try:
            return datetime.fromisoformat(str(raw))
        except (TypeError, ValueError):
            return None
    return None


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _truncate_mar(record, regimen: AntibioticRegimen) -> None:
    """Drop MAR entries for this regimen scheduled after discontinuation_datetime.
    Identifies regimen's MAR by matching order_id = f'req-{regimen.regimen_id}'."""
    if regimen.discontinuation_datetime is None:
        return
    order_id = f"req-{regimen.regimen_id}"
    mars = _get(record, "medication_administrations", [])
    kept = [m for m in mars if not (m.order_id == order_id and m.scheduled_datetime > regimen.discontinuation_datetime)]
    _set(record, "medication_administrations", kept)


def _mark_order_stopped(record, regimen: AntibioticRegimen) -> None:
    """Stop the matching Order: the culture narrowed the empirical regimen, so
    its stop reason is ``de_escalation`` (Issue #4353)."""
    order_id = f"req-{regimen.regimen_id}"
    orders = _get(record, "orders", [])
    for o in orders:
        if o.order_id == order_id:
            stop_order(o, stop_reason=STOP_REASON_DE_ESCALATION)
            return


def _narrow_dose_frequency(drug_key: str) -> tuple[str, str]:
    """Default narrow-target dose + frequency.

    The regimen for normal renal function; the order is dosed for the
    creatinine clearance by ``_apply_renal_dose``. Frequencies match
    ``hai_empirical.yaml`` conventions. The drug table and
    fallback are single-sourced in ``_narrow_dose_defaults.py``.
    """
    return NARROW_DOSE_DEFAULTS.get(drug_key, DEFAULT_NARROW_REGIMEN)


def _apply_pass2(rec, snapshot: datetime, roster: Any, country: str) -> None:
    """walk extensions['antibiotic'] empirical regimens, look
    up the HAI culture via MicrobiologyResult.hai_event_id, pick narrow target
    via ladder, dispatch one of the three outcomes (spec §2.4)."""
    ladder = load_narrow_ladder()
    ext = _get(rec, "extensions", {}) or {}
    regimens: list[AntibioticRegimen] = list(ext.get("antibiotic", []) or [])
    if not regimens:
        return
    micro_list = _get(rec, "microbiology", []) or []

    # Group empirical regimens by hai_event_id
    by_event: dict[str, list[AntibioticRegimen]] = {}
    for r in regimens:
        if r.intent != "empirical":
            continue
        by_event.setdefault(r.hai_event_id, []).append(r)

    hai_events = ext.get("hai", []) or []
    hai_by_id = {ev.hai_id: ev for ev in hai_events}

    new_regimens: list[AntibioticRegimen] = []
    for hai_id, empirical_regimens in by_event.items():
        ev = hai_by_id.get(hai_id)
        if ev is None:
            continue  # defensive: hai event vanished (should not happen)
        micro = next(
            (m for m in micro_list if m.hai_event_id == hai_id),
            None,
        )
        if micro is None or micro.reported_datetime is None:
            continue
        if micro.reported_datetime > snapshot:
            continue  # AD-32: report not available by snapshot

        target = select_narrow_target(
            micro.susceptibilities,
            ladder.get(ev.hai_type, {}).get(ev.organism_snomed, []),
        )
        outcome = narrow_outcome(target, empirical_regimens)

        if outcome == NarrowOutcome.NO_CHANGE:
            continue

        reported = micro.reported_datetime
        if outcome == NarrowOutcome.ELIMINATION:
            for r in empirical_regimens:
                if r.drug_key == target:
                    continue  # keep target unchanged
                r.discontinuation_datetime = reported
                _truncate_mar(rec, r)
                _mark_order_stopped(rec, r)

        elif outcome == NarrowOutcome.SWITCH:
            # Discontinue every empirical regimen, then build new narrowed regimen
            for r in empirical_regimens:
                r.discontinuation_datetime = reported
                _truncate_mar(rec, r)
                _mark_order_stopped(rec, r)
            template = empirical_regimens[0]
            if target is None:
                continue  # type-narrowing gate for str|None target
            narrow_dur = narrow_duration_days(template.start_datetime, reported, template.duration_days)
            narrow_dose, narrow_freq = _narrow_dose_frequency(target)
            narrow_dose = _child_dose(rec, template.encounter_id, target, narrow_dose, country)
            slug = _drug_slug(target)
            # move intent from id suffix to meta.tag[].
            # Regimen_id is now unique by virtue of different drug_slug or
            # (ELIMINATION case) discontinuation, so no narrowed suffix is needed.
            regimen_id = f"{ABX_REGIMEN_ID_PREFIX}{hai_id}-{slug}"
            # Issue #347 guard: same as build_regimens above — validate the
            # composed downstream Order.id length before construction, so a
            # future long drug_key surfaces here rather than at HAPI validation.
            from clinosim.modules.antibiotic.engine import (
                ABX_ORDER_REQ_PREFIX,
                _check_fhir_id_length,
            )

            _check_fhir_id_length(ABX_ORDER_REQ_PREFIX + regimen_id, "MedicationRequest (narrowed)")
            new_regimen = AntibioticRegimen(
                regimen_id=regimen_id,
                hai_event_id=hai_id,
                encounter_id=template.encounter_id,
                drug_key=target,
                dose=narrow_dose,
                route="IV",
                frequency=narrow_freq,
                start_datetime=reported,
                duration_days=narrow_dur,
                intent="narrowed",
            )
            new_regimens.append(new_regimen)
            order_id = f"{ABX_ORDER_REQ_PREFIX}{new_regimen.regimen_id}"
            # Parse narrow_dose to split quantity/unit
            dose_parsed_narrow = parse_dose_string(narrow_dose)
            order = Order(
                order_id=order_id,
                encounter_id=template.encounter_id,
                patient_id=_get(_get(rec, "patient", None), "patient_id", ""),
                order_type=OrderType.MEDICATION,
                display_name=ANTIBIOTIC_DRUGS.get(target, {}).get("name", target),
                ordered_datetime=reported,
                status=OrderStatus.ACCEPTED,
                dose_quantity=dose_parsed_narrow.get("dose_quantity"),
                dose_unit=dose_parsed_narrow.get("dose_unit", ""),
                frequency=narrow_freq,
                frequency_per_day=FREQ_PER_DAY[narrow_freq],
                route="IV",
                duration_days=narrow_dur,
                reason_condition=hai_id,
                medication_intent="narrowed",
            )
            first_dose = _apply_renal_dose(order, new_regimen, rec, country)
            get_or_create_container(rec, "orders", list).append(order)
            _enc_end = _lookup_encounter_end(rec, new_regimen.encounter_id)
            mars = generate_mar_doses(
                new_regimen,
                snapshot_datetime=snapshot,
                order_id=order_id,
                encounter_end_datetime=_enc_end,
                first_dose=first_dose,
            )
            _set_giving_nurse(mars, rec, new_regimen.encounter_id, roster, order_id)
            get_or_create_container(rec, "medication_administrations", list).extend(mars)

    if new_regimens:
        ext = get_or_create_container(rec, "extensions", dict)
        get_or_create_container(ext, "antibiotic", list).extend(new_regimens)
