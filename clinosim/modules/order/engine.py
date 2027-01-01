"""Order engine — v0.1-alpha: lab and medication orders from protocol YAML.

Expands disease protocol order definitions into concrete Order instances with timing.
"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import datetime, time, timedelta
from functools import cache
from pathlib import Path
from typing import Annotated, Any

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, StrictStr

from clinosim.codes import display as registry_display
from clinosim.codes import system_key_for
from clinosim.codes.drugs import drug_classes, drug_ref, is_same_drug, protocol_drug_name
from clinosim.countries import country_slot, lang_for
from clinosim.country_profile import implementation, register_implementation
from clinosim.datafiles import load_validated_yaml
from clinosim.fired_counters import count
from clinosim.locale.free_text import localize_drug_name
from clinosim.locale.i18n import t
from clinosim.locale.loader import order_test_display
from clinosim.locale.localized import language_slot, localized
from clinosim.modules._shared import ORDER_SET_ADMISSION_CARE, ORDER_SET_ADMISSION_INITIAL
from clinosim.modules._shared import get_attr_or_key as _s
from clinosim.modules.facility.hospital_state import delay_cap_minutes, load_hospital_operations
from clinosim.modules.imaging.engine import (
    load_body_sites,
    load_modalities,
    resolve_imaging_procedure_code_key,
)
from clinosim.modules.order._imaging_result_timing import (
    IMAGING_MIN_TOTAL_DELAY_MINUTES,
    IMAGING_NIGHT_HOUR_END,
    IMAGING_NIGHT_HOUR_START,
    IMAGING_NIGHT_MORNING_TARGET_HOUR,
    IMAGING_WEEKEND_MRI_MONDAY_DEFER_MINUTES,
    IMAGING_WEEKEND_MULTIPLIER,
    ROUTINE_CT_SCHEDULE_MEAN_MINUTES,
    ROUTINE_CT_SCHEDULE_STD_MINUTES,
    ROUTINE_ECHO_US_SCHEDULE_MEAN_MINUTES,
    ROUTINE_ECHO_US_SCHEDULE_STD_MINUTES,
    ROUTINE_MRI_SCHEDULE_MEAN_MINUTES,
    ROUTINE_MRI_SCHEDULE_STD_MINUTES,
    ROUTINE_REPORT_MEAN_MINUTES,
    ROUTINE_REPORT_STD_MINUTES,
    ROUTINE_XRAY_SCHEDULE_MEAN_MINUTES,
    ROUTINE_XRAY_SCHEDULE_STD_MINUTES,
    STAT_CT_MRI_SCHEDULE_MEAN_MINUTES,
    STAT_CT_MRI_SCHEDULE_STD_MINUTES,
    STAT_REPORT_MEAN_MINUTES,
    STAT_REPORT_STD_MINUTES,
    STAT_XRAY_SCHEDULE_MEAN_MINUTES,
    STAT_XRAY_SCHEDULE_STD_MINUTES,
)
from clinosim.modules.order._lab_result_timing import (
    CONGESTION_EXTRA_MEAN_MINUTES,
    CONGESTION_PROBABILITY,
    EVENING_HOUR_END,
    EVENING_HOUR_START,
    EVENING_STAFFING_MULTIPLIER,
    LAB_RESULT_MIN_DELAY_MINUTES,
    NIGHT_HOUR_END,
    NIGHT_HOUR_START,
    NIGHT_MORNING_START_HOUR,
    NIGHT_MORNING_START_MINUTE,
    POST_NIGHT_ADDITIONAL_MEAN_MINUTES,
    POST_NIGHT_ADDITIONAL_STD_MINUTES,
    ROUTINE_LAB_BASE_MEAN_MINUTES,
    ROUTINE_LAB_BASE_STD_MINUTES,
    STAT_LAB_BASE_MEAN_MINUTES,
    STAT_LAB_BASE_STD_MINUTES,
    WEEKEND_NON_URGENT_ADDITIONAL_MULTIPLIER,
    WEEKEND_STAFFING_MULTIPLIER,
)
from clinosim.modules.order._order_placement_timing import (
    ADMISSION_IMAGING_PLACEMENT_MEAN_MINUTES,
    ADMISSION_IMAGING_PLACEMENT_STD_MINUTES,
    ADMISSION_LAB_PLACEMENT_MEAN_MINUTES,
    ADMISSION_LAB_PLACEMENT_STD_MINUTES,
    ADMISSION_MED_PLACEMENT_MEAN_MINUTES,
    ADMISSION_MED_PLACEMENT_STD_MINUTES,
    ADMISSION_SUPPORTIVE_PLACEMENT_MEAN_MINUTES,
    ADMISSION_SUPPORTIVE_PLACEMENT_STD_MINUTES,
    DAILY_IMAGING_PLACEMENT_MEAN_MINUTES,
    DAILY_IMAGING_PLACEMENT_STD_MINUTES,
)
from clinosim.modules.order._state_delay_thresholds import (
    NONRESULT_ORDER_TRIVIAL_OFFSET_MINUTES,
    STATE_DELAY_FLOOR_MINUTES,
    STATE_DELAY_JITTER_MEAN,
    STATE_DELAY_JITTER_STD,
)
from clinosim.modules.order.crystalloid_course import bound_fluid_course
from clinosim.modules.order.dose_text import (
    Phase,
    RouteVariant,
    StrengthVariant,
    first_phase,
    parse_route,
    parse_strength,
    split_loading_dose,
    split_phases,
    stated_course_days,
)
from clinosim.modules.order.panel_grouping import classify_lab_specs, load_panel_definitions
from clinosim.modules.order.treatment_classifier import classify_inpatient_supportive
from clinosim.types.encounter import Order, OrderStatus, OrderType

# Text frequency token → times per day. Backed by
# `clinosim/codes/data/frequency-tokens.yaml` (post-#1880 review,
# hardcoded-audit Finding 20) — the same yaml the FHIR Timing.repeat
# resolver uses, so the two paths stay in sync automatically.


def _freq_per_day() -> dict[str, int]:
    from clinosim.locale.loader import load_frequency_tokens

    out: dict[str, int] = {}
    for token, (freq, period, unit) in load_frequency_tokens().items():
        if unit == "d" and period == 1 and freq >= 1:
            out[token] = freq
    return out


# Days per FHIR Timing period unit, for cadences longer than a day. A month is
# counted as 30 days (one dose per calendar-month-length interval), a year as 365.
_DAYS_PER_PERIOD_UNIT = {"d": 1, "wk": 7, "mo": 30, "a": 365}


def _interval_days_by_token() -> dict[str, int]:
    """Frequency token -> days between doses, for once-per-period tokens whose
    period is longer than a day ("weekly" -> 7, "every_other_day" -> 2)."""
    from clinosim.locale.loader import load_frequency_tokens

    out: dict[str, int] = {}
    for token, (freq, period, unit) in load_frequency_tokens().items():
        days = period * _DAYS_PER_PERIOD_UNIT.get(unit, 0)
        if freq == 1 and days > 1:
            out[token] = days
    return out


def dosing_interval_days(frequency: str) -> int | None:
    """Days between doses of an order whose frequency label is a cadence longer
    than a day ("WEEKLY" -> 7, "MONTHLY" -> 30, "QOD" -> 2); ``None`` for a
    daily or shorter cadence (Issue #2982)."""
    return _interval_days_by_token().get((frequency or "").strip().lower())


def place_imaging_orders(
    disease_protocol: Any,
    encounter_id: str,
    patient_id: str,
    admission_dt: datetime,
    day_index: int,
    severity: str,
    rng: np.random.Generator,
    sequence_counter: dict[str, int],
    ed_period: tuple[datetime, datetime] | None = None,
) -> list[Order]:
    """Emit one Order(OrderType.IMAGING) per matching imaging_orders[] entry.

    ``ed_period`` (Issue #3434): for the admission day (``day_index`` 0) of a
    via-ED admission, the study is ordered in the ED, from the ED arrival
    (``workup_order_time``); the draw is unchanged.

    Filter rules:
      - spec.day must equal day_index (admission day = 0, next day = 1, …)
      - if spec.only_if_severity is non-empty, severity must be in the list
    No Order is emitted for non-matching specs.

    For matching specs:
      - resolve procedure_code via body_sites.yaml[body_site].procedure_codes[key].loinc
      - emit one Order per spec; multi-view info is preserved in Order.imaging_views
        and expanded into ImagingStudy Series by the imaging enricher (Task 4)
      - sequence_counter["I"] is incremented per-Order and used in order_id (threads
        across admission + daily calls so IDs are unique within the encounter)
      - if spec.views is empty, fall back to modalities.yaml[modality].default_views_by_body_site

    Spec access is via _s() (get_attr_or_key) so this function accepts both:
      - ImagingOrderSpec Pydantic objects (production path from DiseaseProtocol)
      - plain dicts (unit test stubs via _StubProtocol)
    """
    imaging_specs = getattr(disease_protocol, "imaging_orders", None) or []
    if not imaging_specs:
        return []

    body_sites = load_body_sites()
    modalities = load_modalities()
    orders: list[Order] = []

    for spec in imaging_specs:
        if _s(spec, "day", 0) != day_index:
            continue
        only_if = _s(spec, "only_if_severity", [])
        if only_if and severity not in only_if:
            continue

        modality_key: str = _s(spec, "modality", "")
        body_site_key: str = _s(spec, "body_site", "")
        contrast: bool = _s(spec, "contrast", False)
        urgency: str = _s(spec, "urgency", "routine")
        # Issue #3024: the reason is a language map ({en, ja}) in the disease
        # YAML; a plain string is the English text (the SR emit path then
        # falls back to it for JP).
        _indication = _s(spec, "clinical_indication", "")
        clinical_indication: str = _indication if isinstance(_indication, str) else language_slot(_indication, "en")
        clinical_indication_ja: str = "" if isinstance(_indication, str) else language_slot(_indication, "ja")
        abnormal_rate: dict = dict(_s(spec, "abnormal_rate_by_severity", {}))

        body_site = body_sites.get(body_site_key)
        if not body_site:
            raise ValueError(f"imaging_orders[].body_site='{body_site_key}' not found in body_sites.yaml")
        modality_def = modalities.get(modality_key)
        if not modality_def:
            raise ValueError(f"imaging_orders[].modality='{modality_key}' not found in modalities.yaml")

        views: list[str] = list(_s(spec, "views", []))
        if not views:
            views = list((modality_def.get("default_views_by_body_site") or {}).get(body_site_key, []))

        code_key = resolve_imaging_procedure_code_key(modality_key, body_site_key, views, contrast)
        proc = (body_site.get("procedure_codes") or {}).get(code_key)
        if not proc:
            raise ValueError(f"body_sites.yaml[{body_site_key}].procedure_codes['{code_key}'] not found")

        sequence_counter["I"] = sequence_counter.get("I", 0) + 1
        _offset_minutes = int(rng.normal(DAILY_IMAGING_PLACEMENT_MEAN_MINUTES, DAILY_IMAGING_PLACEMENT_STD_MINUTES))
        if ed_period is not None and day_index == 0:
            ordered_dt = workup_order_time(ed_period, _offset_minutes)
        else:
            ordered_dt = admission_dt + timedelta(days=day_index, minutes=_offset_minutes)
        # META #1805 Phase B.2 Part 2: body_sites procedure_codes[*].
        # display_en / display_ja fields were retired. The imaging Order's
        # display_name resolves via the LOINC authority
        # (clinosim/codes/data/loinc.yaml) with code_lookup against the
        # procedure's loinc field. Fall back to the loinc code string
        # when the authority has no entry (forward-compat).

        _order_display = registry_display("loinc", proc["loinc"], "en") or proc["loinc"]
        order = Order(
            order_id=f"ORD-{encounter_id}-I{sequence_counter['I']:02d}",
            encounter_id=encounter_id,
            patient_id=patient_id,
            order_type=OrderType.IMAGING,
            order_code=proc["loinc"],
            order_code_system="loinc",
            display_name=_order_display,
            urgency=urgency,
            clinical_intent=clinical_indication,
            clinical_intent_ja=clinical_indication_ja,
            ordered_datetime=ordered_dt,
            status=OrderStatus.PLACED,
            imaging_modality=modality_key,
            imaging_body_site_code=body_site["snomed"],
            imaging_views=views,
            imaging_spec_meta={"abnormal_rate_by_severity": abnormal_rate, "contrast": contrast},
            # Issue #3242: the admission day's imaging is part of the initial workup.
            order_set=ORDER_SET_ADMISSION_INITIAL if day_index == 0 else "",
        )
        orders.append(order)

    return orders


def _report_group(body_site_key: str) -> str:
    """The body-site group whose studies read alike: the site's
    ``report_template_site`` (cervical / lumbar spine -> spine), else itself."""
    return str((load_body_sites().get(body_site_key) or {}).get("report_template_site") or body_site_key)


# The id of a legacy display-name admission imaging order (``ADM-I00``; with the
# co-disease infix of Issue #3392, ``ADM-CI00``).
_LEGACY_ADMISSION_IMAGING_ID = re.compile(r"-ADM-[A-Z]?I\d+$")


def imaging_study_keys(orders: list[Order]) -> set[tuple[str, str]]:
    """The ``(modality, report group)`` of every imaging order of ``orders``,
    structured or legacy display-name (Issue #3392): two orders with one key
    are the same study of the same body part."""
    from clinosim.modules.imaging.engine import body_site_key_from_snomed
    from clinosim.modules.imaging.inference import infer_imaging_metadata

    keys: set[tuple[str, str]] = set()
    for o in orders:
        if o.order_type != OrderType.IMAGING:
            continue
        if o.imaging_modality and o.imaging_body_site_code:
            keys.add((o.imaging_modality, _report_group(body_site_key_from_snomed(o.imaging_body_site_code))))
        elif not o.imaging_modality:
            meta = infer_imaging_metadata(o.display_name or "")
            if meta:
                keys.add((meta["modality"], _report_group(meta["body_site_key"])))
    return keys


def drop_legacy_duplicate_imaging(admission_orders: list[Order], structured_orders: list[Order]) -> list[Order]:
    """``admission_orders`` without the legacy display-name imaging orders
    (``order_protocols.admission_orders.imaging``) that a structured day-0 order
    already covers (Issue #3394).

    The legacy list carries no abnormal rate, so its study always read normal
    while the structured study of the same body part read abnormal by severity:
    one note reported both. A legacy order is dropped when a structured order
    has the same modality and the same report group (``_report_group``), or when
    it is a whole-body study (``covers_other_sites``) and a structured order of
    its modality exists. The structured order wins; a legacy order with no
    structured counterpart, or whose name resolves to no study, stays. The
    legacy order is still placed first, so the stay's RNG stream is unchanged.
    """
    if not structured_orders:
        return admission_orders
    from clinosim.modules.imaging.engine import body_site_key_from_snomed
    from clinosim.modules.imaging.inference import infer_imaging_metadata

    covered: set[tuple[str, str]] = set()
    modalities: set[str] = set()
    for o in structured_orders:
        if o.imaging_modality and o.imaging_body_site_code:
            modalities.add(o.imaging_modality)
            covered.add((o.imaging_modality, _report_group(body_site_key_from_snomed(o.imaging_body_site_code))))

    sites = load_body_sites()
    kept: list[Order] = []
    for o in admission_orders:
        if (
            o.order_type == OrderType.IMAGING
            and not o.imaging_modality
            and _LEGACY_ADMISSION_IMAGING_ID.search(o.order_id)
        ):
            meta = infer_imaging_metadata(o.display_name or "")
            if meta:
                site = meta["body_site_key"]
                if (meta["modality"], _report_group(site)) in covered or (
                    (sites.get(site) or {}).get("covers_other_sites") and meta["modality"] in modalities
                ):
                    continue
        kept.append(o)
    return kept


def enrich_medication_order(order: Order, dose_str: str = "") -> Order:
    """Populate dose/frequency/route fields by parsing display_name and dose_str.

    Idempotent — safe to call multiple times. Mutates and returns the order.
    """
    # Try the explicit dose string first, then fall back to display_name
    parsed = parse_dose_string(dose_str) if dose_str else {}
    if not parsed:
        parsed = parse_dose_string(order.display_name)

    if order.dose_quantity is None and parsed.get("dose_quantity") is not None:
        order.dose_quantity = parsed["dose_quantity"]
    if not order.dose_unit and parsed.get("dose_unit"):
        order.dose_unit = parsed["dose_unit"]
    if not order.frequency and parsed.get("frequency"):
        order.frequency = parsed["frequency"]
    if order.frequency_per_day is None and parsed.get("frequency_per_day") is not None:
        order.frequency_per_day = parsed["frequency_per_day"]
    if parsed.get("single_dose") and not order.single_dose:
        order.single_dose = True
        order.frequency_per_day = order.frequency_per_day or 1
    # Issue #1337: chronic home meds arrive with ``order.frequency = "daily"``
    # (from ``HomeMedication.frequency = "daily"`` upstream), but
    # ``parse_dose_string("50mcg")`` finds no frequency token in the numeric
    # dose string, so ``frequency_per_day`` stays None. That defaults the
    # MAR scheduler in ``generate_mar`` to ``[8, 14, 20]`` (TID PO) — a
    # doubled-to-tripled-dose emit for every once-daily home med
    # (Levothyroxine 100 % of 26 JP encounters, Enalapril, Sodium bicarb,
    # …). Fill from the label directly here when parse_dose_string missed.
    if order.frequency_per_day is None and order.frequency:
        _label = str(order.frequency).lower().strip()
        _derived = _freq_per_day().get(_label)
        if _derived is not None:
            order.frequency_per_day = _derived
    if not order.route and parsed.get("route"):
        order.route = parsed["route"]
    # Issue #3640: the course length the dose text states; an explicit numeric
    # ``duration_days`` is kept.
    if order.duration_days is None and parsed.get("duration_days") is not None:
        order.duration_days = parsed["duration_days"]
    # Fallback: heuristic from drug name (PO is the default for tablets)
    if not order.route and order.display_name:
        from clinosim.modules.order.route import determine_route

        order.route = determine_route(order.display_name, order.clinical_intent or "")
        count("order.route.enrichment")
    # Default frequency when a dose is set but no frequency was parsed: a
    # continuous infusion (a drip, a per-minute / per-hour rate) runs
    # continuously, like an order written "continuous" (Issue #2812); one
    # timed infusion ("IV over 2h") is a single dose (Issue #3043); anything
    # else is assumed daily.
    if order.dose_quantity is not None and not order.frequency:
        # Issue #3912: a stated cadence the engine does not know is a data
        # error, never "once a day".
        _unknown = unrecognized_cadence(f"{dose_str} {order.display_name}")
        if _unknown is not None:
            raise ValueError(
                f"unrecognized dosing frequency {_unknown!r} in {dose_str or order.display_name!r}: "
                "add it to codes/data/frequency-tokens.yaml"
            )
        from clinosim.modules.order.absolute_dose import is_continuous_infusion, is_one_time_infusion

        # The rate unit may survive only in dose_unit (a renamed product order).
        if is_continuous_infusion(f"{dose_str} {order.display_name} {order.dose_unit or ''}"):
            order.frequency = "continuous"
            order.frequency_per_day = _freq_per_day().get("continuous")
        elif is_one_time_infusion(f"{dose_str} {order.display_name}"):
            order.frequency = "once"
            order.frequency_per_day = 1
            order.single_dose = True
        else:
            order.frequency = "daily"
            order.frequency_per_day = 1
    return order


def repeats_order(candidate: Order, order: Order) -> bool:
    """Whether ``candidate`` orders exactly what ``order`` orders: the same drug
    (``same_drug``), dose, dose unit, route and frequency, read as
    :func:`enrich_medication_order` reads them (Issue #4083). Neither order is
    changed. A writer checks a new order against the running order of its drug
    with it: an order that repeats it changes nothing and is not placed."""
    a, b = enrich_medication_order(replace(candidate)), enrich_medication_order(replace(order))
    return is_same_drug(a.drug_id or a.display_name, b.drug_id or b.display_name) and (
        a.dose_quantity,
        (a.dose_unit or "").lower(),
        (a.route or "").upper(),
        (a.frequency or "").upper(),
    ) == (b.dose_quantity, (b.dose_unit or "").lower(), (b.route or "").upper(), (b.frequency or "").upper())


# Issue #3865: "<bolus> bolus, then <infusion at a stated rate>" ("60U/kg bolus
# (max 4000U), then 12U/kg/h IV (max 1000U/h)"). The infusion part must state a
# per-time rate ("12U/kg/h", "5mg/h"): "10% bolus then 60min infusion"
# (alteplase) and "400-800mg IV bolus then infusion" are one order.
_BOLUS_THEN = re.compile(r"^(?P<bolus>.*?\bbolus\b[^,]*?)\s*,?\s*then\s+(?P<infusion>.+)$", re.IGNORECASE)
_STATED_RATE = re.compile(
    r"\d(?:\.\d+)?\s*(?:mg|mcg|ug|mL|U|units|IU|mEq)\s*/\s*(?:kg\s*/\s*)?(?:min|hr|h)\b", re.IGNORECASE
)


def split_bolus_then_infusion(dose_str: str) -> tuple[str, str] | None:
    """``(bolus, infusion)`` of a "<bolus> bolus, then <infusion at a stated
    rate>" dose string (Issue #3865); ``None`` for any other dose string."""
    text = (dose_str or "").strip()
    if split_loading_dose(text):
        return None
    m = _BOLUS_THEN.match(text)
    if not m or not _STATED_RATE.search(m.group("infusion")):
        return None
    return m.group("bolus").strip(), m.group("infusion").strip()


# Issue #3912: a cadence written as a range of hours ("q8-12h") is given at its
# longer interval (the lower dose count), and a repeat interval shorter than an
# hour ("q5min x3", "q10-20min") is an acute bolus series given as one bolus on
# the order's day: neither is the daily default.
_HOUR_RANGE_CADENCE = re.compile(r"\bq\s?(\d+)\s?-\s?(\d+)\s?h\b")
_MINUTE_CADENCE = re.compile(r"\bq\s?\d+(?:\s?-\s?\d+)?\s?min\b")
# A cadence-looking phrase of a dose or frequency string: "q6months", "q8-12h",
# "q5min", "every 6 months".
_CADENCE_PHRASE = re.compile(r"\bq\s?\d+(?:\s?-\s?\d+)?\s?[a-z]+\b|\bevery[\s_]+\d+[\s_]+[a-z]+\b")
_HOURS_PER_DAY = 24


def _apply_range_cadence(s_lower: str, result: dict[str, Any]) -> None:
    if re.search(r"\bprn\b", s_lower):
        return  # an as-needed range keeps the PRN label (Issue #2085)
    m = _HOUR_RANGE_CADENCE.search(s_lower)
    if m:
        longer = int(m.group(2))
        if longer > 0:
            result["frequency"] = re.sub(r"\s+", "", m.group(0))
            result["frequency_per_day"] = max(1, _HOURS_PER_DAY // longer)
        return
    m = _MINUTE_CADENCE.search(s_lower)
    if m:
        result["frequency"] = re.sub(r"\s+", "", m.group(0))
        result["single_dose"] = True


def _is_cadence_recognized(phrase: str) -> bool:
    key = " ".join(phrase.lower().replace("_", " ").split())
    known = {t.replace("_", " ") for t in (*_freq_per_day(), *_interval_days_by_token())}
    compact = key.replace(" ", "")
    return (
        key in known
        or compact in known
        or bool(_HOUR_RANGE_CADENCE.fullmatch(compact))
        or bool(_MINUTE_CADENCE.fullmatch(compact))
    )


def unrecognized_cadence(text: str) -> str | None:
    """The first cadence phrase of a dose or frequency string that the order
    engine cannot resolve, ``None`` when every one resolves (Issue #3912).

    An unresolved cadence used to fall through to the daily default, so a
    "60mg SC q6months" injection was given every day."""
    for m in _CADENCE_PHRASE.finditer((text or "").lower()):
        if not _is_cadence_recognized(m.group(0)):
            return m.group(0)
    return None


def parse_dose_string(dose_str: str) -> dict[str, Any]:
    """Parse a dose string like '500mg PO BID' into structured fields.

    Returns dict with keys: dose_quantity, dose_unit, frequency, frequency_per_day, route,
    and ``duration_days`` when the text states the course length (Issue #3640).
    All keys may be missing if unparseable. A "X loading, then Y" string is
    the maintenance regimen Y (Issue #3002: the loading dose is given once,
    see :func:`split_loading_dose`).
    """
    result: dict[str, Any] = {}
    if not dose_str:
        return result

    s = dose_str.strip()
    _loading = split_loading_dose(s)
    if _loading:
        s = _loading[1]
    # Issue #3864: "15mg PO BID x21 days, then 20mg PO daily" is given as its
    # first phase (15 mg BID) when it starts; the later phase's "daily" is not
    # the order's frequency. A course that continues after the first phase
    # states no stop (``stated_course_days`` reads the whole text).
    full_text = s
    _phase = first_phase(s)
    if _phase is not None:
        s = _phase

    # Dose quantity + unit. Two-tier match:
    # 1. BSA / weight-based dose (e.g. "85mg/m2", "6mg/kg", "500mg/m2") —
    #    matched first so the compound unit is not truncated to bare "mg".
    #    Issue #1331: chemo cycle drugs in ``chemo_regimens.yaml`` (Oxaliplatin
    #    85mg/m2, Leucovorin 400mg/m2, Trastuzumab 6mg/kg, etc.) previously
    #    fell through to no-match here, leaving ``Order.dose_quantity`` /
    #    ``dose_unit`` unset and FHIR ``MedicationRequest.dosageInstruction[]
    #    .doseAndRate[].doseQuantity`` empty (only ``dosageInstruction.text``
    #    populated). UCUM accepts ``mg/m2`` / ``mg/kg`` / ``mcg/kg`` as valid
    #    unit tokens (BSA/weight-normalised), and ``clinosim.codes.ucum.ucum_quantity``
    #    routes them through unchanged.
    # 2. Plain-unit dose (e.g. "500mg", "1.5g", "1000IU", "0.4mg") —
    #    fallback for non-BSA doses; also catches "3.75mg" (Leuprorelin).
    # 0. Issue #2752: a rate ("0.3ug/kg/min", "12U/kg/h", "5mg/h") keeps its
    #    per-time unit when it is the order's first quantity; the dose of a
    #    "bolus then infusion" order is its leading bolus amount.
    # Issue #4291: a milliequivalent amount ("100 mEq IV") or rate ("10 mEq/h")
    # is a dose; a per-litre strength ("20 mEq/L in IV fluids") is not.
    # The strength variants are named in ``order/dose_text.py`` (Issue #4509).
    first = parse_strength(s, variant=StrengthVariant.ORDER_FIRST_QUANTITY)
    m = parse_strength(s[first.start() :], variant=StrengthVariant.ORDER_RATE_ANCHORED) if first else None
    if not m:
        m = parse_strength(s, variant=StrengthVariant.ORDER_PER_BODY)
    if not m:
        # Issue #2861: a combination strength ("875/125mg", "160/800mg") is one
        # tablet of two ingredients; the dose is the first ingredient's amount
        # (the plain pattern below would take the second number).
        m = parse_strength(s, variant=StrengthVariant.ORDER_COMBINATION_FIRST)
    if not m:
        # Issue #4348: a count of vials ("1 vial", BCG) is a dose.
        m = parse_strength(s, variant=StrengthVariant.ORDER_AMOUNT)
    if m:
        try:
            result["dose_quantity"] = float(m.group(1))
            result["dose_unit"] = re.sub(r"\s+", "", m.group(2)).replace("/hr", "/h")
            if result["dose_unit"].lower() in ("puffs", "vials"):  # Issue #3594: 2 puffs -> 2 puff
                result["dose_unit"] = result["dose_unit"][:-1]
            # Issue #4908: a count of tablets or capsules ("1 tablet", "2 caps") is a dose.
            result["dose_unit"] = {
                "tablets": "tablet",
                "tab": "tablet",
                "tabs": "tablet",
                "caps": "capsule",
                "cap": "capsule",
                "capsules": "capsule",
            }.get(result["dose_unit"].lower(), result["dose_unit"])
            # "10 units IV" was read as "u" (the pattern met "U" before "units") and "5000U" as "U": one
            # spelling for the unit of insulin and heparin, alone or at the head of a rate ("units/kg").
            head, slash, rest = result["dose_unit"].partition("/")
            if head.lower() in ("u", "unit", "units"):
                result["dose_unit"] = f"U{slash}{rest}"
        except ValueError:
            pass

    # Issue #3865: the maximum written with the dose ("60U/kg bolus (max 4000U)").
    from clinosim.modules.order.absolute_dose import written_maximum

    _max = written_maximum(s)
    if _max is not None:
        result["dose_max_quantity"] = _max

    # Route (PO, IV, SC, IM, SL, topical, inhaled, PR, NG)
    route = parse_route(s, variant=RouteVariant.ORDER)
    if route:
        result["route"] = route

    # Frequency tokens
    s_lower = s.lower()
    for token, per_day in _freq_per_day().items():
        # Use word boundaries for safety
        if re.search(rf"\b{re.escape(token)}\b", s_lower):
            result["frequency"] = token
            result["frequency_per_day"] = per_day
            break
    else:
        # Issue #2982: a cadence longer than a day ("70mg PO weekly") keeps its
        # label (no per-day count), so the order is not defaulted to daily.
        for token in _interval_days_by_token():
            if re.search(rf"\b{re.escape(token)}\b", s_lower):
                result["frequency"] = token
                break
        else:
            _apply_range_cadence(s_lower, result)
    # Issue #2085: keep the PRN qualifier ("1000mg IV q6h PRN" -> "q6h PRN") so
    # the MAR gives the drug on demand and FHIR emits asNeededBoolean.
    if re.search(r"\bprn\b", s_lower):
        result["frequency"] = f"{result.get('frequency', '')} PRN".strip()

    course_days = stated_course_days(full_text)
    if course_days is not None:
        result["duration_days"] = course_days

    return result


def _build_lab_order(
    *,
    order_id: str,
    encounter_id: str,
    patient_id: str,
    lab_spec: dict,
    ordered_datetime: datetime,
    ordered_by: str,
    panel_key: str,
    clinical_intent: str,
    clinical_intent_ja: str = "",
    order_set: str = "",
) -> Order:
    """Build a single LAB Order (shared by admission + daily, panel + stand-alone).

    Urgency defaults to ``lab_spec.get("urgency", "routine")`` so YAML-declared
    urgency is honoured uniformly across all four call sites (admission panel,
    admission stand-alone, daily panel, daily stand-alone).  RNG draws happen at
    the call site BEFORE this helper is invoked, so the RNG sequence is unchanged.

    Issue #871: ``clinical_intent_ja`` (default empty) carries the JP display
    of the intent for consumption by the FHIR ``ServiceRequest.reasonCode.text``
    emitter. Empty string means "no JA authored" and the emitter falls back
    to the EN ``clinical_intent``.
    """
    return Order(
        order_id=order_id,
        encounter_id=encounter_id,
        patient_id=patient_id,
        order_type=OrderType.LAB,
        order_code=lab_spec.get("code_loinc", lab_spec.get("test", "")),
        order_code_system="loinc" if lab_spec.get("code_loinc") else "",
        display_name=lab_spec["test"],
        urgency=lab_spec.get("urgency", "routine"),
        clinical_intent=clinical_intent,
        clinical_intent_ja=clinical_intent_ja,
        ordered_datetime=ordered_datetime,
        ordered_by=ordered_by,
        status=OrderStatus.PLACED,
        panel_key=panel_key,
        order_set=order_set,
    )


def protocol_drug_order_code_system(spec: dict, country: str) -> str:
    """Code-system key of :func:`protocol_drug_order_code` (Issue #2378):
    the country's drug code system (``yj`` JP, ``rxnorm`` US; country profile,
    Issue #3143), ``""`` when there is no code."""
    if not protocol_drug_order_code(spec, country):
        return ""
    return system_key_for("drug", country)


@register_implementation("drug_order_code", "catalog_code")
def _catalog_drug_order_code(spec: dict, country: str) -> str:
    """The catalog code of the drug in the country's drug code system (US: the
    RxCUI; Issue #2378: the inline ``code_rxnorm`` values named other drugs —
    labetalol carried ketoconazole's RxCUI — and are removed from the disease
    YAMLs); ``""`` when the drug is not catalogued."""
    from clinosim.codes.drugs import get_drug

    rec = get_drug(str(spec.get("drug_id") or "") or drug_ref(str(spec.get("drug_name") or "")))
    return rec.codes.get(system_key_for("drug", country), "") if rec is not None else ""


def protocol_drug_order_code(spec: dict, country: str) -> str:
    """Order code of a disease-YAML drug entry (Issue #2351): the
    ``drug_order_code`` implementation the country profile names (Issue
    #3194) — US ``catalog_code`` (the catalog RxCUI), JP ``jp_route_product``
    (the YJ product for the drug and its route,
    ``clinosim/countries/jp/drug_order_code.py``)."""
    return str(implementation("drug_order_code", country)(spec, country))


def _apply_weight_based_bolus(order: Order, detail: str, weight_kg: float | None) -> None:
    """A "N mL/kg bolus" supportive order (Issue #2611) is one dose of N mL per
    kg of the patient's weight, given once — not N mL every day."""
    m = parse_strength(detail or "", variant=StrengthVariant.ML_PER_KG_BOLUS)
    if not m or not weight_kg:
        return
    order.dose_quantity = float(round(float(m.group(1)) * float(weight_kg)))
    order.dose_unit = "mL"
    order.frequency = "once"
    order.frequency_per_day = 1
    order.single_dose = True


def _category_name(category: str, lang: str) -> str:
    """An order category slug ("IV_fluid") in ``lang`` from the med_terms
    category table (Issue #3107); the slug as written when it is not listed."""
    from clinosim.locale.loader import load_med_terms
    from clinosim.locale.localized import localized

    cats = {str(k).lower(): v for k, v in (load_med_terms().get("categories") or {}).items()}
    key = str(category or "").strip().lower()
    entry = cats.get(key) or cats.get(key.replace("_", " "))
    return localized(entry, lang, fallback=str(category)) if entry else str(category)


_ADMISSION_ORDER_SETS = Path(__file__).resolve().parent / "reference_data" / "admission_order_sets.yaml"


class _AdmissionOrderSets(BaseModel):
    """Shape of ``admission_order_sets.yaml`` (Issue #3242)."""

    model_config = ConfigDict(extra="forbid")

    care_supportive_types: list[Annotated[StrictStr, Field(min_length=1)]] = Field(min_length=1)
    supportive_type_abbreviations: list[Annotated[StrictStr, Field(pattern=r"^[A-Z][A-Z0-9]*$")]] = Field(min_length=1)
    drugs_section_pointer_phrases: list[Annotated[StrictStr, Field(min_length=1)]] = Field(min_length=1)


def _load_admission_order_sets() -> dict[str, Any]:
    return load_validated_yaml(_ADMISSION_ORDER_SETS, _AdmissionOrderSets)


@cache
def load_admission_care_supportive_types() -> frozenset[str]:
    """Supportive order types that are ward care written with the admission
    (``Order.order_set`` ``"admission_care"``), not initial ED orders."""
    return frozenset(_load_admission_order_sets()["care_supportive_types"])


_SUPPORTIVE_TYPE_SHAPE = re.compile(r"[A-Za-z0-9]+(?:_[A-Za-z0-9]+)*")


def validate_supportive_type(value: str) -> str:
    """``value`` when it is spelled as a supportive order type is: lower-case words joined by ``_``, where a
    word of ``supportive_type_abbreviations`` (``admission_order_sets.yaml``) keeps its capitals
    (``IV_fluid``, ``NPO``). Raises ``ValueError`` otherwise, so a type has one spelling."""
    abbreviations = frozenset(_load_admission_order_sets()["supportive_type_abbreviations"])
    if not _SUPPORTIVE_TYPE_SHAPE.fullmatch(value):
        raise ValueError(f"supportive type {value!r} is not words joined by '_' (for example 'fall_precautions')")
    for word in value.split("_"):
        if word in abbreviations:
            continue
        if word.upper() in abbreviations:
            raise ValueError(
                f"supportive type {value!r}: the abbreviation {word.upper()!r} is written in capitals "
                "(supportive_type_abbreviations, modules/order/reference_data/admission_order_sets.yaml)"
            )
        if word != word.lower():
            raise ValueError(
                f"supportive type {value!r}: {word!r} is neither lower case nor an abbreviation of "
                "supportive_type_abbreviations (modules/order/reference_data/admission_order_sets.yaml); "
                f"write {word.lower()!r}, or add the abbreviation to that list"
            )
    return value


def is_drugs_section_pointer(detail: str) -> bool:
    """True when a supportive line only points to the protocol's drugs section
    ("... (see drugs section)"): its drug, dose and route come from the
    country's drug entry there, so the line is not a drug order (Issue #3596)."""
    lowered = detail.lower()
    return any(phrase.lower() in lowered for phrase in _load_admission_order_sets()["drugs_section_pointer_phrases"])


def _first_line_order_id(encounter_id: str, med_idx: int, id_infix: str = "") -> str:
    """Order id of the ``med_idx``-th ``drugs.first_line`` entry of an admission
    (``id_infix`` marks the orders of a co-disease, Issue #3392)."""
    return f"ORD-{encounter_id}-ADM-{id_infix}M{med_idx + 1:02d}"


def first_line_alternative_groups(
    protocol: Any, encounter_id: str, country: str, id_infix: str = ""
) -> tuple[tuple[str, ...], ...]:
    """Issue #3274: the order ids :func:`place_admission_orders` gives the
    ``drugs.first_line`` entries of ``country`` when the block declares
    ``select: one_of`` — alternatives in order of preference, of which the
    drug-safety gate gives only the first that passes
    (``simulator.medication_pipeline.apply_drug_safety_gate_to_orders``).
    ``()`` when every entry is to be ordered."""
    from clinosim.modules.disease.protocol import FIRST_LINE_SELECT_ALL, FIRST_LINE_SELECT_ONE_OF

    block = (_s(protocol, "drugs", None) or {}).get("first_line") or {}
    if not isinstance(block, dict) or block.get("select", FIRST_LINE_SELECT_ALL) != FIRST_LINE_SELECT_ONE_OF:
        return ()
    entries = block.get(country.lower(), [])
    if isinstance(entries, dict):
        entries = [entries]
    ids = tuple(
        _first_line_order_id(encounter_id, i, id_infix) for i, spec in enumerate(entries) if isinstance(spec, dict)
    )
    return (ids,) if len(ids) > 1 else ()


def pre_incision_leads(protocol: Any, encounter_id: str, country: str) -> dict[str, int]:
    """``{order id: minutes before incision}`` of the ``drugs.first_line`` entries of ``country`` that are a
    pre-incision dose (``pre_incision_minutes``, Issue #5261)."""
    entries = ((_s(protocol, "drugs", None) or {}).get("first_line") or {}).get(country.lower(), [])
    if isinstance(entries, dict):
        entries = [entries]
    return {
        _first_line_order_id(encounter_id, i): spec["pre_incision_minutes"]
        for i, spec in enumerate(entries)
        if isinstance(spec, dict) and spec.get("pre_incision_minutes")
    }


def regimen_order_name(drug: str, dose: str) -> str:
    """The display name of an order that states its regimen: the drug, then
    the dose as written ("Meropenem 500mg IV q12h"); the drug alone without a
    dose (Issue #4341)."""
    return f"{drug} {dose}".strip()


def protocol_medication_orders(
    med_spec: dict[str, Any],
    *,
    order_id: str,
    encounter_id: str,
    patient_id: str,
    country: str,
    ordered_datetime: datetime,
    ordered_by: str,
    urgency: str = "stat",
    order_set: str = ORDER_SET_ADMISSION_INITIAL,
) -> list[Order]:
    """The medication order(s) of one protocol drug entry (``drugs.first_line``
    style): one order, or for an "X loading, then Y" dose the one-time loading
    order and the maintenance order replacing it (Issue #3002).

    Issue #4269: an entry whose dose states no cadence takes its ``frequency``
    key ("20mg" + ``frequency: daily``), the field the discharge
    prescription reads, and an entry's ``instruction`` (a language map: the
    INR target of a titrated drug) is the order's note, in the output language
    (English when the language is missing). Draws nothing."""
    dose_str = med_spec.get("dose", "")
    parsed = parse_dose_string(dose_str)
    if not parsed.get("frequency") and med_spec.get("frequency"):
        _cadence = parse_dose_string(str(med_spec["frequency"]))
        for _key in ("frequency", "frequency_per_day"):
            if _cadence.get(_key):
                parsed[_key] = _cadence[_key]
    _instruction = (
        localized(med_spec["instruction"], lang_for(country_slot(country))) if med_spec.get("instruction") else ""
    )
    count("order.protocol_medication.instruction_note", when=bool(_instruction))
    # Issue #4335: an entry whose dose is not an amount (a topical application)
    # states its dose instruction (``dose_text``), which the order and its
    # administrations record.
    count("order.protocol_medication.dose_instruction", when=bool(med_spec.get("dose_text")))
    # Issue #4291: a milliequivalent dose or rate (potassium, bicarbonate).
    count("order.protocol_medication.milliequivalent_dose", when=str(parsed.get("dose_unit", "")).startswith("mEq"))
    drug_name = protocol_drug_name(med_spec) or "Unknown"
    order = Order(
        order_id=order_id,
        encounter_id=encounter_id,
        patient_id=patient_id,
        order_type=OrderType.MEDICATION,
        order_code=protocol_drug_order_code(med_spec, country),
        order_code_system=protocol_drug_order_code_system(med_spec, country),
        display_name=drug_name,
        urgency=urgency,
        clinical_intent=t("encounter_intent.first_line", "en", drug=drug_name),
        # Issue #871: JA display for JP SR reasonCode.text. `drug_name`
        # is preserved as-is (may be EN or already-JA depending on the
        # disease YAML source); localize_drug_name is a rendering-layer
        # concern for downstream display.
        clinical_intent_ja=t("encounter_intent.first_line", "ja", drug=localize_drug_name(drug_name, "ja")),
        ordered_datetime=ordered_datetime,
        ordered_by=ordered_by,
        status=OrderStatus.PLACED,
        dose_quantity=parsed.get("dose_quantity"),
        dose_unit=parsed.get("dose_unit", ""),
        frequency=parsed.get("frequency", ""),
        # Issue #3912: a repeat bolus series ("q5min x3") is one bolus.
        frequency_per_day=parsed.get("frequency_per_day") or (1 if parsed.get("single_dose") else None),
        single_dose=bool(parsed.get("single_dose")),
        route=parsed.get("route") or med_spec.get("route", ""),
        duration_days=med_spec.get("duration_days", parsed.get("duration_days")),
        dose_max_quantity=parsed.get("dose_max_quantity"),
        fluid_regimen=str(med_spec.get("regimen") or ""),
        order_set=order_set,
        notes=[{"text": _instruction}] if _instruction else [],
        dose_text_ja=language_slot(med_spec.get("dose_text"), "ja"),
        dose_text_en=language_slot(med_spec.get("dose_text"), "en"),
    )
    # Issue #4341: an antibiotic is named with its regimen, as the day loop
    # names the antibiotics it starts (``regimen_order_name``), so a note lists
    # every antibiotic the same way; the renal dose decided at placement
    # rewrites the strength and interval in this name.
    _states_regimen = "antibiotic" in drug_classes(drug_name) and bool(dose_str)
    count("order.protocol_medication.regimen_named", when=_states_regimen)
    if _states_regimen:
        order.display_name = regimen_order_name(drug_name, dose_str)
    out: list[Order] = []
    _bolus = split_bolus_then_infusion(dose_str)
    if _bolus:
        # Issue #3865: a one-time bolus and the infusion that runs on from it
        # at the rate the protocol states (never the infusion default of
        # another indication). The infusion is given from the bolus, not the
        # next day, and follows the bolus's drug-safety verdict
        # (``prior_order_id``). No RNG draw.
        bolus_parsed = parse_dose_string(_bolus[0])
        infusion_parsed = parse_dose_string(_bolus[1])
        bolus_order = replace(
            order,
            dose_quantity=bolus_parsed.get("dose_quantity"),
            dose_unit=bolus_parsed.get("dose_unit", ""),
            dose_max_quantity=bolus_parsed.get("dose_max_quantity"),
            frequency="once",
            frequency_per_day=1,
            route=bolus_parsed.get("route") or order.route,
            duration_days=None,
            single_dose=True,
            notes=[],
        )
        order.order_id = f"{order_id}-INFUSION"
        order.urgency = "routine"
        order.prior_order_id = bolus_order.order_id
        order.dose_quantity = infusion_parsed.get("dose_quantity")
        order.dose_unit = infusion_parsed.get("dose_unit", "")
        order.dose_max_quantity = infusion_parsed.get("dose_max_quantity")
        order.frequency = "continuous"
        order.frequency_per_day = _freq_per_day().get("continuous")
        order.route = infusion_parsed.get("route") or order.route
        order.duration_days = med_spec.get("duration_days", infusion_parsed.get("duration_days"))
        return [bolus_order, order]
    _phases = split_phases(dose_str)
    if _phases:
        return phased_orders(order, _phases, drug_name, _states_regimen)
    _loading = split_loading_dose(dose_str)
    if _loading:
        # Issue #3002: "X loading, then Y" is a one-time loading order and
        # the maintenance order Y written with it, given from the next day.
        # The maintenance order replaces the loading order
        # (MedicationRequest.priorPrescription). No extra RNG draw.
        load_parsed = parse_dose_string(_loading[0])
        loading = replace(
            order,
            dose_quantity=load_parsed.get("dose_quantity"),
            dose_unit=load_parsed.get("dose_unit", ""),
            frequency="once",
            frequency_per_day=1,
            route=load_parsed.get("route") or order.route,
            duration_days=None,
            single_dose=True,
            notes=[],
        )
        if _states_regimen:
            loading.display_name = regimen_order_name(drug_name, _loading[0])
            order.display_name = regimen_order_name(drug_name, _loading[1])
        out.append(loading)
        order.order_id = f"{order_id}-MAINT"
        order.urgency = "routine"
        order.prior_order_id = loading.order_id
        order.administration_start = datetime.combine(order.ordered_datetime.date() + timedelta(days=1), time())
    # Issue #5261: a pre-incision prophylaxis entry is one dose, not a daily drug. With an operation its
    # administration is timed on the incision (``medication_pipeline.time_pre_incision_doses``).
    if med_spec.get("pre_incision_minutes"):
        count("order.protocol_medication.pre_incision_dose")
        order.frequency, order.frequency_per_day, order.single_dose = "once", 1, True
    out.append(order)
    return out


def phased_orders(order: Order, phases: list[Phase], drug_name: str, states_regimen: bool) -> list[Order]:
    """One order per phase of a phased dose text (Issue #4899): each starts where the one before ends
    (``administration_start`` / ``administration_end``) and supersedes it (``prior_order_id``). A phase of days
    starts at the start of a day; a phase of minutes or hours follows its predecessor at once. A phase that
    states a rate is a continuous infusion, one "over N min" is one dose. Draws nothing."""
    base_id = order.order_id
    start = order.ordered_datetime
    orders: list[Order] = []
    template = replace(order, notes=[])
    for n, phase in enumerate(phases):
        parsed = parse_dose_string(phase.text)
        step = order if n == 0 else replace(template)
        step.order_id = base_id if n == 0 else f"{base_id}-PHASE{n + 1}"
        step.dose_quantity = parsed.get("dose_quantity")
        step.dose_unit = parsed.get("dose_unit", "")
        step.dose_max_quantity = parsed.get("dose_max_quantity")
        step.route = parsed.get("route") or order.route
        step.duration_days = None
        step.single_dose = False
        step.frequency = parsed.get("frequency", "")
        step.frequency_per_day = parsed.get("frequency_per_day")
        if _STATED_RATE.search(phase.text):
            step.frequency = "continuous"
            step.frequency_per_day = _freq_per_day().get("continuous")
        elif phase.length is not None and phase.length < timedelta(hours=1):
            step.frequency, step.frequency_per_day, step.single_dose = "once", 1, True
        if states_regimen:
            step.display_name = regimen_order_name(drug_name, phase.text)
        if n > 0:
            step.urgency = "routine"
            step.prior_order_id = orders[-1].order_id
            step.administration_start = start
            orders[-1].administration_end = start
        if phase.length is not None:
            begin = step.administration_start or order.ordered_datetime
            start = begin + phase.length
            if phase.length >= timedelta(days=1):
                start = datetime.combine(start.date(), time())
            if n == len(phases) - 1:
                step.administration_end = start
        orders.append(step)
    count("order.protocol_medication.phased", len(orders))
    return orders


_SHARED_DOSE_TAIL = re.compile(r"^[A-Za-z][\w'-]*\s+(\d.*)$", re.DOTALL)


def _is_ingredient_already_ordered(order: Order, placed: list[Order]) -> bool:
    """Whether a medication order of the same ingredient as ``order`` (by drug
    catalogue identity; an unidentified drug is never a duplicate) is already
    among ``placed`` (Issue #3915)."""

    def _ingredient(o: Order) -> str:
        return o.drug_id or drug_ref((o.display_name or "").split(": ", 1)[-1])

    drug = _ingredient(order)
    return bool(drug) and any(o.order_type == OrderType.MEDICATION and _ingredient(o) == drug for o in placed)


def supportive_detail_raw(sup: dict[str, Any], country: str) -> str:
    """The English ``detail`` an admission ``supportive[]`` entry is ordered
    with: the country's ``locale_detail`` variant (Issue #1323) else the shared
    ``detail``, with an "X or Y" alternative reduced to its primary plus the
    shared numeric rate/frequency tail. Shared with the localization guard."""
    locale_detail = sup.get("locale_detail") or {}
    detail_raw = str(locale_detail.get(country_slot(country)) or sup.get("detail", "") or "")
    for splitter in (" or ", " OR ", " または "):
        if splitter in detail_raw:
            primary, tail = detail_raw.split(splitter, 1)
            primary = primary.strip()
            # Session-98 F6 (empty_dose): in "<A> or <B> <dose>" (B a single
            # name followed by the dose, e.g. "NS or LR 500-1000mL bolus, then
            # 125-250mL/h") the dose is shared by both alternatives, so it is
            # glued to the primary and the dose parser populates
            # ``dose_quantity``. Any other tail is not a shared dose (Issue
            # #3427): the primary alone is kept, never a number picked out of
            # the second alternative.
            shared = _SHARED_DOSE_TAIL.match(tail.strip())
            return f"{primary} {shared.group(1)}" if shared else primary
    return detail_raw


def workup_order_time(ed_period: tuple[datetime, datetime], minutes: int) -> datetime:
    """Order time of a work-up order of a via-ED admission (Issue #3434): the
    ED arrival plus the placement offset, kept within the ED period."""
    start, end = ed_period
    return min(max(start + timedelta(minutes=minutes), start), end)


def place_admission_orders(
    protocol: dict,
    patient_id: str,
    encounter_id: str,
    admission_datetime: datetime,
    country: str,
    rng: np.random.Generator,
    ordered_by: str = "",
    patient_age: int | None = None,
    patient_weight_kg: float | None = None,
    id_infix: str = "",
    ed_period: tuple[datetime, datetime] | None = None,
    course_time_scale: float = 1.0,
    reused_tests: frozenset[str] = frozenset(),
) -> list[Order]:
    """Expand protocol admission orders into concrete Order instances.

    ``reused_tests`` (Issue #4701): admission lab and imaging names that
    already have a valid result from the pre-operative visit; no order is placed
    for them.

    ``course_time_scale`` (Issue #4048): how many times faster than authored the
    stay's clinical course runs (``clinical_course.course_time_scale``); the
    steps of a ``schedule`` on the course clock end on that scale.

    ``id_infix`` (Issue #3392) is put after ``ADM-`` in every order id, so the
    orders of a mixed admission's co-disease (placed with their own RNG) have
    ids that never meet those of the primary disease.

    Reads order_protocols.admission_orders from disease YAML.
    Falls back to drugs/expected_lab_distributions if order_protocols not defined.

    ``patient_age`` (Issue #1306) — when provided and the patient is
    younger than the pediatric anticoagulation ceiling from
    ``prophylaxis_rules.yaml``, ``DVT_prophylaxis: Enoxaparin`` supportive
    entries are dropped. AAP / CHEST 2019 pediatric VTE guidelines do
    not recommend routine chemoprophylaxis for pediatric inpatients.
    Mirrors the gate already present in ``modules/prophylaxis.engine
    .should_skip_dvt_prophylaxis`` (Issue #1276) — that gate covers the
    enricher-driven emit path; this call site covers the disease-YAML
    supportive-orders fallback path.

    ``ed_period`` (Issue #3434) — ``(ED arrival, ED end)`` of a patient
    admitted through the ED. The work-up (labs, imaging, first-line drugs) is
    ordered in the ED: its order time is the ED arrival plus the same
    placement offset, bounded by the ED period. Ward orders (the supportive
    block) stay at ``admission_datetime``. Only the anchor changes; the draws are
    the ones of a stay without an ED period.
    """
    orders: list[Order] = []

    def _workup_time(minutes: int) -> datetime:
        if ed_period is None:
            return admission_datetime + timedelta(minutes=minutes)
        return workup_order_time(ed_period, minutes)

    def _supportive_time(minutes: int, ward_order: bool) -> datetime:
        # The initial treatment (oxygen, nebulised bronchodilator, antipyretic,
        # a fluid bolus) is written in the ED; ward care and the maintenance
        # IV fluid at admission.
        if ed_period is None or ward_order:
            return admission_datetime + timedelta(minutes=minutes)
        return workup_order_time(ed_period, minutes)

    # Prefer YAML order_protocols, fall back to legacy structure
    order_protocols = protocol.get("order_protocols", {})
    admission = order_protocols.get("admission_orders", {})

    if not admission.get("labs"):
        # Fallback: the admission lab names of expected_lab_distributions (a
        # list since Issue #4483; a mapping's keys are its names).
        lab_names = protocol.get("expected_lab_distributions", {}).get("admission", [])
        admission["labs"] = [{"test": name, "urgency": "stat"} for name in lab_names]

    if not admission.get("supportive"):
        admission["supportive"] = [
            {"type": "IV_fluid", "detail": "NS 125 mL/h", "drug_id": "normal_saline", "regimen": "maintenance"},
            {"type": "DVT_prophylaxis", "detail": "Enoxaparin 2000IU SC daily"},
        ]

    # Issue #1306 pediatric filter is now folded into the per-entry
    # DVT_prophylaxis suppression below (see the Issue #1342 comment on
    # the supportive-loop). The list-shape is preserved so downstream
    # loop iteration and its per-iteration ``rng.normal`` cursor
    # position stay byte-stable; only the Order APPEND is skipped.
    _ = patient_age  # noqa: F841 — read inside the supportive loop below

    if not admission.get("imaging"):
        admission["imaging"] = [{"test": "Chest_Xray", "urgency": "stat"}]

    # Medications: from drugs.first_line (always from drugs section)
    drugs = protocol.get("drugs", {})
    first_line_list = drugs.get("first_line", {}).get(country, [])
    if isinstance(first_line_list, dict):
        first_line_list = [first_line_list]
    admission["medications"] = {"first_line": {country: first_line_list}}

    # Lab orders (panel-aware grouping for PR1 ServiceRequest).
    # Probability filter runs before classify_lab_specs so that borderline
    # panels (optional components dropping below min_components) resolve
    # correctly — the classifier only sees specs that will actually be ordered.
    panels = load_panel_definitions()
    lab_specs: list[dict[str, Any]] = []
    for lab_spec in admission.get("labs", []):
        prob = lab_spec.get("probability", 1.0)
        if prob < 1.0 and rng.random() > prob:
            continue  # optional test, not ordered this time
        lab_specs.append(lab_spec)

    panel_groups, stand_alones = classify_lab_specs(lab_specs, panels)

    # Emit panel Orders: all members share ordered_datetime for the same panel.
    # Urgency is taken from the first/anchor member of each panel — all members
    # are part of the same draw, so mixing urgency within a panel SR is ambiguous.
    # sorted() ensures deterministic emission order (AD-16).
    order_seq = 0
    for panel_name in sorted(panel_groups.keys()):
        members = panel_groups[panel_name]
        panel_time = _workup_time(
            int(rng.normal(ADMISSION_LAB_PLACEMENT_MEAN_MINUTES, ADMISSION_LAB_PLACEMENT_STD_MINUTES))
        )
        for lab_spec in members:
            orders.append(
                _build_lab_order(
                    order_id=f"ORD-{encounter_id}-ADM-{id_infix}L{order_seq:02d}",
                    encounter_id=encounter_id,
                    patient_id=patient_id,
                    lab_spec=lab_spec,
                    ordered_datetime=panel_time,
                    ordered_by=ordered_by,
                    panel_key=panel_name,
                    clinical_intent=t("encounter_intent.admission_workup", "en", test=lab_spec["test"]),
                    # Issue #871: JA display for JP SR reasonCode.text.
                    clinical_intent_ja=t(
                        "encounter_intent.admission_workup", "ja", test=order_test_display(lab_spec["test"], "ja")
                    ),
                    order_set=ORDER_SET_ADMISSION_INITIAL,
                )
            )
            order_seq += 1

    # Emit stand-alone Orders: each test has its own independent datetime.
    for lab_spec in stand_alones:
        orders.append(
            _build_lab_order(
                order_id=f"ORD-{encounter_id}-ADM-{id_infix}L{order_seq:02d}",
                encounter_id=encounter_id,
                patient_id=patient_id,
                lab_spec=lab_spec,
                ordered_datetime=_workup_time(
                    int(rng.normal(ADMISSION_LAB_PLACEMENT_MEAN_MINUTES, ADMISSION_LAB_PLACEMENT_STD_MINUTES))
                ),
                ordered_by=ordered_by,
                panel_key="",
                clinical_intent=t("encounter_intent.admission_workup", "en", test=lab_spec["test"]),
                # Issue #871: JA display for JP SR reasonCode.text.
                clinical_intent_ja=t(
                    "encounter_intent.admission_workup", "ja", test=order_test_display(lab_spec["test"], "ja")
                ),
                order_set=ORDER_SET_ADMISSION_INITIAL,
            )
        )
        order_seq += 1

    # One order per analyte (Issue #3869); every draw above is already consumed.
    orders[:] = drop_redundant_scalar_labs(orders)

    # Medication orders (all first-line drugs, not just the first)
    meds = admission.get("medications", {})
    first_line_raw = meds.get("first_line", {}).get(country.lower(), [])
    if isinstance(first_line_raw, dict):
        first_line_raw = [first_line_raw]
    for med_idx, med_spec in enumerate(first_line_raw):
        if not isinstance(med_spec, dict):
            continue
        schedule = med_spec.get("schedule")
        if med_spec.get("only_if"):
            # Issue #4887: ordered by the day loop on the first day the record shows its condition
            # (``volume_gated_orders``). The placement-time draw is still made: the stay's stream is unchanged.
            rng.normal(ADMISSION_MED_PLACEMENT_MEAN_MINUTES, ADMISSION_MED_PLACEMENT_STD_MINUTES)
            continue
        course = protocol_medication_orders(
            {**med_spec, "dose": schedule["steps"][0]["dose"]} if schedule else med_spec,
            order_id=_first_line_order_id(encounter_id, med_idx, id_infix),
            encounter_id=encounter_id,
            patient_id=patient_id,
            country=country,
            ordered_datetime=_workup_time(
                int(rng.normal(ADMISSION_MED_PLACEMENT_MEAN_MINUTES, ADMISSION_MED_PLACEMENT_STD_MINUTES))
            ),
            ordered_by=ordered_by,
        )
        for fluid in course:
            if med_spec.get("start_after_hours"):
                # A later step of a titration is written with the first step (same order time).
                first_step = next((o for o in orders if o.drug_id == fluid.drug_id and o.fluid_regimen), None)
                if first_step is not None:
                    fluid.ordered_datetime = first_step.ordered_datetime
            bound_fluid_course(fluid, med_spec)
            if med_spec.get("start_after_hours") and fluid.administration_start is not None:
                # Issue #4905: a later step is in force from its start and supersedes the step before, which
                # ends then (so no two steps of one regimen run at once, as ``link_dose_steps`` does).
                before = [o for o in orders if o.drug_id == fluid.drug_id and o.fluid_regimen]
                if before:
                    fluid.ordered_datetime = fluid.administration_start
                    fluid.prior_order_id = before[-1].order_id
                    before[-1].administration_end = before[-1].end_datetime = fluid.administration_start
        orders.extend(course)
        # Issue #4048: the later steps of a drug given in steps (a bronchodilator
        # stepped down over the stay), each its own order. No RNG draw.
        if schedule:
            from clinosim.modules.order.dose_steps import link_dose_steps

            step_orders = [course]
            for step in schedule["steps"][1:]:
                step_orders.append(
                    protocol_medication_orders(
                        {**med_spec, "dose": step["dose"]},
                        order_id=_first_line_order_id(encounter_id, med_idx, id_infix),
                        encounter_id=encounter_id,
                        patient_id=patient_id,
                        country=country,
                        ordered_datetime=course[0].ordered_datetime,
                        ordered_by=ordered_by,
                    )
                )
            orders.extend(link_dose_steps(step_orders, schedule, admission_datetime, course_time_scale))
        # Issue #4113: the oral step-down the entry names (a ``discharge_oral``
        # entry) is ordered with the parenteral course and given in hospital
        # from the course's end (``step_down.link_step_down``). No RNG draw.
        # Issue #4112: a criteria-driven step-down (``step_down_criteria``) is ordered in the day loop
        # when the patient meets them, not here.
        if med_spec.get("step_down") and not med_spec.get("step_down_criteria"):
            from clinosim.modules.order.step_down import link_step_down, step_down_entry

            oral_spec = step_down_entry(drugs, country, str(med_spec["step_down"]))
            if oral_spec is None:
                raise ValueError(f"no discharge_oral entry for step_down {med_spec['step_down']!r}")
            oral = protocol_medication_orders(
                oral_spec,
                order_id=_first_line_order_id(encounter_id, med_idx, id_infix),
                encounter_id=encounter_id,
                patient_id=patient_id,
                country=country,
                ordered_datetime=course[0].ordered_datetime,
                ordered_by=ordered_by,
            )
            link_step_down(course, oral, admission_datetime)
            orders.extend(oral)

    from clinosim.modules.order.maintenance_iv_fluid import load_maintenance_iv_fluid_rules

    maintenance_regimen = load_maintenance_iv_fluid_rules().maintenance_regimen

    # Supportive orders — classify into medication vs. care plan/therapy via
    # the canonical treatment_classifier (single source of truth shared with
    # the ED treatment path in simulator/emergency.py; J5 pattern prevention).
    for i, sup in enumerate(admission.get("supportive", [])):
        sup_type = sup.get("type", "")
        # Issue #1323: locale-aware detail. Prior to this fix
        # ``supportive[].detail`` was a single locale-blind string, so
        # COPD exacerbation admissions on US always emitted
        # ``Prednisolone`` (JP-form corticosteroid) from the shared
        # supportive block AND ``Prednisone`` (US-form) from the
        # locale-aware ``drugs.discharge_oral`` block, giving 65 % of
        # US COPD exacerbation encounters a duplicate steroid pair.
        # Fix: a supportive item may now carry an optional
        # ``locale_detail: {jp: "...", us: "..."}`` map — when set,
        # pick the country-appropriate variant; fall back to the shared
        # ``detail`` when the map is absent. Old YAML entries keep
        # working unchanged.
        detail_raw = supportive_detail_raw(sup, country)
        order_type = classify_inpatient_supportive(detail_raw, sup_type)
        # Issue #4398: a fluid medication is named by its fluid and rate; the
        # protocol category is not part of the name (it stays in the order's
        # intent) and the maintenance-fluid rule reads the regimen the line
        # states (``fluid_regimen``), not the name.
        regimen = str(sup.get("regimen") or "")
        named_by_fluid = bool(regimen) and order_type == OrderType.MEDICATION
        count("order.maintenance_iv_fluid.regimen_matched", when=named_by_fluid and regimen == maintenance_regimen)
        order = Order(
            order_id=f"ORD-{encounter_id}-ADM-{id_infix}S{i:02d}",
            encounter_id=encounter_id,
            patient_id=patient_id,
            order_type=order_type,
            order_code="",
            display_name=detail_raw if named_by_fluid else f"{sup['type']}: {detail_raw}",
            fluid_regimen=regimen,
            # Issue #4335: the cadence the line states when its detail has none (a titrated infusion).
            frequency=str(sup.get("frequency") or ""),
            supportive_type=sup_type,
            # Issue #4398: the drug a protocol line declares (``drug_id``), not
            # the catalog name found first in its free-text detail ("NS with
            # thiamine given first" is saline); "" resolves from the name.
            drug_id=str(sup.get("drug_id") or "") if order_type == OrderType.MEDICATION else "",
            urgency="routine",
            clinical_intent=t("encounter_intent.supportive", "en", type=sup["type"]),
            # Issue #871: JA display for JP SR reasonCode.text.
            # Issue #3107: the order category's Japanese name (med_terms).
            clinical_intent_ja=t("encounter_intent.supportive", "ja", type=_category_name(sup["type"], "ja")),
            ordered_datetime=_supportive_time(
                int(
                    rng.normal(ADMISSION_SUPPORTIVE_PLACEMENT_MEAN_MINUTES, ADMISSION_SUPPORTIVE_PLACEMENT_STD_MINUTES)
                ),
                ward_order=sup_type in load_admission_care_supportive_types()
                or (named_by_fluid and regimen == maintenance_regimen),
            ),
            ordered_by=ordered_by,
            status=OrderStatus.PLACED,
            # Issue #3242: ward care written with the admission is not part of
            # the initial (ED) orders.
            order_set=(
                ORDER_SET_ADMISSION_CARE
                if sup_type in load_admission_care_supportive_types()
                else ORDER_SET_ADMISSION_INITIAL
            ),
            # Issue #4335: a titrated fluid states its dose instruction.
            dose_text_ja=language_slot(sup.get("dose_text"), "ja"),
            dose_text_en=language_slot(sup.get("dose_text"), "en"),
        )
        count("order.supportive.dose_instruction", when=bool(sup.get("dose_text")))
        count("order.supportive.declared_drug", when=bool(sup.get("drug_id")))
        if sup.get("permissive_hypertension"):
            # Issue #3557: the structured limits (not parsed from the text).
            from clinosim.modules.order.permissive_hypertension import PermissiveHypertension

            order.permissive_hypertension = PermissiveHypertension.model_validate(
                sup["permissive_hypertension"]
            ).model_dump()
        # P1-3: Enrich MEDICATION orders with dose from detail_raw
        # so dose_quantity / dose_unit are correctly set (not display_name).
        if order_type == OrderType.MEDICATION:
            enrich_medication_order(order, dose_str=detail_raw)
            _apply_weight_based_bolus(order, detail_raw, patient_weight_kg)
            bound_fluid_course(order, sup)
        # Issue #1342 (and #1306 pediatric): DVT_prophylaxis is emitted
        # by the ``modules/prophylaxis/enricher.enrich_prophylaxis``
        # POST_ENCOUNTER enricher — the single canonical path with
        # LOS ≥ 48 h + contraindication + pediatric-age-ceiling gates
        # already wired. Prior to this fix, the enricher emitted
        # ``Enoxaparin 40 mg SC daily`` while THIS supportive-orders path
        # ALSO emitted ``Enoxaparin 2000IU SC daily`` (from disease-YAML
        # ``supportive: DVT_prophylaxis`` entries or the fallback
        # default), producing two MedicationRequests with mismatched
        # units on every adult inpatient. Skip the append here so the
        # enricher becomes the single source of truth. The list-shape
        # (and ``rng.normal`` cursor above) is preserved so downstream
        # RNG-dependent logic is byte-stable — only the emitted Order
        # count for DVT_prophylaxis drops by one per affected encounter.
        #
        # Pediatric extra gate: on pediatric patients (age <
        # ``pediatric_anticoag_ceiling``), the enricher itself already
        # skips (Issue #1276), so no orders are emitted here EITHER,
        # closing the leak Issue #1306 originally targeted.
        if sup_type == "DVT_prophylaxis":
            continue
        # Issue #3596: a line that only points to the drugs section is not an
        # order (it would name one alternative with a defaulted route); the
        # drug comes from ``drugs.first_line`` of the patient's country. Kept
        # after the order build so the RNG cursor above stays unchanged.
        if is_drugs_section_pointer(detail_raw):
            continue
        # Issue #3915: a supportive medication is not ordered when the same
        # ingredient is already ordered (the first-line drug, or an earlier
        # supportive line); the first order stays. Kept after the order build
        # so the RNG cursor above stays unchanged.
        if order_type == OrderType.MEDICATION and _is_ingredient_already_ordered(order, orders):
            continue
        orders.append(order)

    # Imaging orders
    for i, img_spec in enumerate(admission.get("imaging", [])):
        order = Order(
            order_id=f"ORD-{encounter_id}-ADM-{id_infix}I{i:02d}",
            encounter_id=encounter_id,
            patient_id=patient_id,
            order_type=OrderType.IMAGING,
            order_code=img_spec.get("code_cpt", ""),
            order_code_system="cpt" if img_spec.get("code_cpt") else "",
            display_name=img_spec.get("test", "Imaging"),
            urgency=img_spec.get("urgency", "stat"),
            clinical_intent=t("encounter_intent.admission_imaging", "en", test=img_spec.get("test", "")),
            # Issue #871: JA display for JP SR reasonCode.text.
            clinical_intent_ja=t(
                "encounter_intent.admission_imaging", "ja", test=order_test_display(img_spec.get("test", ""), "ja")
            ),
            ordered_datetime=_workup_time(
                int(rng.normal(ADMISSION_IMAGING_PLACEMENT_MEAN_MINUTES, ADMISSION_IMAGING_PLACEMENT_STD_MINUTES))
            ),
            ordered_by=ordered_by,
            status=OrderStatus.PLACED,
            order_set=ORDER_SET_ADMISSION_INITIAL,
        )
        orders.append(order)

    # Issue #4701: a test the pre-operative visit already resulted is not ordered
    # again. Filtered after every order is built, so no draw moves.
    return [
        o
        for o in orders
        if o.order_type not in (OrderType.LAB, OrderType.IMAGING) or o.display_name not in reused_tests
    ]


def drop_redundant_scalar_labs(orders: list[Order]) -> list[Order]:
    """Drop a stand-alone lab order for an analyte the same call already orders
    through a panel order or an earlier stand-alone order (Issue #3869).

    A protocol that lists ``BMP`` and also ``K`` / ``Glucose`` would place two
    orders for one specimen's analyte, each resulted with independent noise, so
    one draw would carry two disagreeing values. A panel that overlaps another
    panel (``ABG_or_VBG`` and ``BMP`` both hold HCO3) is a different specimen and
    is kept. Called after every random draw of the placement, so the RNG stream
    is unchanged."""
    from clinosim.modules.observation.engine import lab_panel_components
    from clinosim.modules.observation.order_routing import lab_analytes

    def is_scalar_lab(o: Order) -> bool:
        return o.order_type == OrderType.LAB and not o.panel_key and not lab_panel_components(o.display_name)

    covered: set[str] = set()
    for o in orders:
        if o.order_type == OrderType.LAB and not is_scalar_lab(o):
            covered |= lab_analytes(o.display_name)
    kept: list[Order] = []
    for o in orders:
        if is_scalar_lab(o):
            analyte = lab_analytes(o.display_name)
            if analyte <= covered:
                continue
            covered |= analyte
        kept.append(o)
    return kept


def place_daily_lab_orders(
    protocol: dict,
    patient_id: str,
    encounter_id: str,
    day_number: int,
    order_time: datetime,
    lab_frequency_multiplier: float,
    rng: np.random.Generator,
    ordered_by: str = "",
) -> list[Order]:
    """Place daily monitoring lab orders per protocol. Reads from YAML order_protocols.daily_monitoring."""
    orders: list[Order] = []

    # Read from YAML, fall back to defaults
    order_protocols = protocol.get("order_protocols", {})
    daily_monitoring = order_protocols.get("daily_monitoring", {})
    daily_labs = daily_monitoring.get(
        "labs",
        [
            {"test": "CRP", "frequency": "daily"},
            {"test": "WBC", "frequency": "daily"},
            {"test": "Creatinine", "frequency": "daily"},
        ],
    )

    # Build effective_specs (post-filter) before classify_lab_specs so that
    # borderline panels resolve on the actually-ordered set (same pattern as
    # place_admission_orders, see comment there).
    effective_specs: list[dict[str, Any]] = []
    for lab_spec in daily_labs:
        freq = lab_spec.get("frequency", "daily")
        jp_mod = lab_spec.get("japan_modifier", 1.0)

        # Optional tests (probability < 1.0): physician discretion
        prob = lab_spec.get("probability", 1.0)
        if prob < 1.0 and rng.random() > prob:
            continue

        # Every_N_days frequency
        if freq == "every_3_days" and day_number % 3 != 0:
            continue

        # Apply frequency: "daily" with modifier < 1.0 means skip some days
        effective_freq = jp_mod * lab_frequency_multiplier
        if freq == "daily" and effective_freq < 1.0:
            if rng.random() > effective_freq:
                continue

        effective_specs.append(lab_spec)

    # Panel-aware grouping — daily monitoring typically yields stand-alone Orders
    # (1-3 tests rarely meet any panel's min_components), but the same code path
    # handles both correctly.  sorted() ensures deterministic emission (AD-16).
    panels = load_panel_definitions()
    panel_groups, stand_alones = classify_lab_specs(effective_specs, panels)

    order_seq = 0
    for panel_name in sorted(panel_groups.keys()):
        members = panel_groups[panel_name]
        # Daily monitoring panels share the morning round order_time.
        for lab_spec in members:
            orders.append(
                _build_lab_order(
                    order_id=f"ORD-{encounter_id}-D{day_number:02d}-L{order_seq:02d}",
                    encounter_id=encounter_id,
                    patient_id=patient_id,
                    lab_spec=lab_spec,
                    ordered_datetime=order_time,
                    ordered_by=ordered_by,
                    panel_key=panel_name,
                    clinical_intent=t("encounter_intent.day_monitoring", "en", day=day_number, test=lab_spec["test"]),
                    # Issue #871: JA display for JP SR reasonCode.text.
                    clinical_intent_ja=t(
                        "encounter_intent.day_monitoring",
                        "ja",
                        day=day_number,
                        test=order_test_display(lab_spec["test"], "ja"),
                    ),
                )
            )
            order_seq += 1

    for lab_spec in stand_alones:
        orders.append(
            _build_lab_order(
                order_id=f"ORD-{encounter_id}-D{day_number:02d}-L{order_seq:02d}",
                encounter_id=encounter_id,
                patient_id=patient_id,
                lab_spec=lab_spec,
                ordered_datetime=order_time,
                ordered_by=ordered_by,
                panel_key="",
                clinical_intent=t("encounter_intent.day_monitoring", "en", day=day_number, test=lab_spec["test"]),
                # Issue #871: JA display for JP SR reasonCode.text.
                clinical_intent_ja=t(
                    "encounter_intent.day_monitoring",
                    "ja",
                    day=day_number,
                    test=order_test_display(lab_spec["test"], "ja"),
                ),
            )
        )
        order_seq += 1

    return drop_redundant_scalar_labs(orders)


def lab_turnaround_cap_minutes(urgency: str, hospital_ops: dict | None) -> float | None:
    """The configured lab turnaround cap (minutes) for an order's urgency.

    ``delay_limits.lab.max_delay_minutes.<stat|routine>`` of ``hospital_ops``; with
    no hospital configuration (``None`` or empty: forced scenarios and
    unknown-condition admissions run without a hospital state) the default
    hospital configuration applies, read through its loader (Issue #4082).
    """
    return delay_cap_minutes("lab", urgency, hospital_ops or load_hospital_operations())


def morning_run_start(order: Order) -> datetime | None:
    """The start of the morning laboratory run a routine night collection waits for.

    ``None`` for a stat order and for a collection outside the night hours
    (``NIGHT_HOUR_START`` to ``NIGHT_HOUR_END``).
    """
    ordered = order.ordered_datetime
    hour = ordered.hour
    if order.urgency == "stat" or not (hour >= NIGHT_HOUR_START or hour < NIGHT_HOUR_END):
        return None
    run = ordered.replace(hour=NIGHT_MORNING_START_HOUR, minute=NIGHT_MORNING_START_MINUTE, second=0)
    if hour >= NIGHT_HOUR_START:
        run += timedelta(days=1)
    return run


def lab_result_time(
    order: Order,
    delay_minutes: float,
    cap_minutes: float | None,
    *,
    after_run_minutes: float = 0.0,
    ed_collected: bool = False,
) -> datetime:
    """The result time of a lab order: the one rule for both timing models (Issue #4082).

    ``delay_minutes`` is the analytic turnaround from the collection and
    ``after_run_minutes`` the turnaround from the start of the morning run; both are
    held at ``cap_minutes`` (``None``: no configured cap), so no multiplier, extra
    delay or jitter applied before carries a result past the cap. A routine
    night collection (``morning_run_start``) is resulted no earlier than the
    run start plus ``after_run_minutes``; that result may lie more than the cap
    after the collection. A specimen collected in the ED phase of a stay
    admitted through the ED (``ed_collected``) is not deferred: the laboratory
    that serves the ED works around the clock, so it is resulted ``delay_minutes``
    (held at the cap) after its collection (Issue #4099).
    """
    if cap_minutes is not None:
        delay_minutes = min(delay_minutes, cap_minutes)
        after_run_minutes = min(after_run_minutes, cap_minutes)
    result = order.ordered_datetime + timedelta(minutes=delay_minutes)
    run = None if ed_collected else morning_run_start(order)
    if run is not None:
        result = max(result, run + timedelta(minutes=after_run_minutes))
    return result


def calculate_lab_result_time(
    order: Order,
    rng: np.random.Generator,
    hospital_ops: dict | None = None,
    *,
    ed_collected: bool = False,
) -> datetime:
    """Calculate when a lab result becomes available without a hospital state.

    Models real-world delays: urgency, time of day, weekday, random congestion.
    The result time is decided by ``lab_result_time`` with the configured cap
    of ``hospital_ops`` (``lab_turnaround_cap_minutes``), as in the state model.
    A night collection draws the base and the after-run turnaround whether or
    not it is ``ed_collected`` (Issue #4099); an ED collection is resulted from
    the base delay, with no congestion draw, so the stream draws the same
    numbers either way.
    """
    base_delay_minutes: float
    if order.urgency == "stat":
        base_delay_minutes = float(rng.normal(STAT_LAB_BASE_MEAN_MINUTES, STAT_LAB_BASE_STD_MINUTES))
    else:
        base_delay_minutes = float(rng.normal(ROUTINE_LAB_BASE_MEAN_MINUTES, ROUTINE_LAB_BASE_STD_MINUTES))

    cap = lab_turnaround_cap_minutes(order.urgency, hospital_ops)
    hour = order.ordered_datetime.hour
    weekday = order.ordered_datetime.weekday()  # 0=Mon, 6=Sun

    # Night: a routine collection waits for the morning run (the base delay is
    # drawn and not used, as before, so the stream does not move). The run's
    # turnaround has the same floor as a daytime one, so no result precedes
    # the run it waits for.
    night = morning_run_start(order) is not None
    if night:
        after_run = float(rng.normal(POST_NIGHT_ADDITIONAL_MEAN_MINUTES, POST_NIGHT_ADDITIONAL_STD_MINUTES))
        if not ed_collected:
            return lab_result_time(order, 0.0, cap, after_run_minutes=max(LAB_RESULT_MIN_DELAY_MINUTES, after_run))
        # Issue #4099: the ED laboratory runs at night; the after-run draw is
        # taken and not used, and the congestion draw below is not taken, so
        # the draws match the deferred night order.

    # Weekend delay: lab staff reduced, processing slower
    if weekday >= 5:  # Saturday/Sunday
        base_delay_minutes *= WEEKEND_STAFFING_MULTIPLIER
        if order.urgency != "stat":
            base_delay_minutes *= WEEKEND_NON_URGENT_ADDITIONAL_MULTIPLIER

    # Random congestion: ~15% chance of significant delay (equipment busy, batch processing)
    if not night and rng.random() < CONGESTION_PROBABILITY:
        congestion_extra = float(rng.exponential(CONGESTION_EXTRA_MEAN_MINUTES))
        base_delay_minutes += congestion_extra

    # Evening: reduced staff, slight delay
    if EVENING_HOUR_START <= hour < EVENING_HOUR_END:
        base_delay_minutes *= EVENING_STAFFING_MULTIPLIER

    delay = max(LAB_RESULT_MIN_DELAY_MINUTES, base_delay_minutes)
    return lab_result_time(order, delay, cap, ed_collected=ed_collected)


def calculate_imaging_result_time(
    order: Order,
    rng: np.random.Generator,
) -> datetime:
    """Calculate when imaging is performed and result available.

    Models: scheduling delay + exam duration + reporting delay.
    CT/MRI have longer waits than X-ray.
    """
    ordered = order.ordered_datetime
    hour = ordered.hour
    weekday = ordered.weekday()

    imaging_name = order.display_name.upper()

    # Scheduling delay (time from order to exam start)
    if order.urgency == "stat":
        if "CT" in imaging_name or "MRI" in imaging_name:
            schedule_delay = float(rng.normal(STAT_CT_MRI_SCHEDULE_MEAN_MINUTES, STAT_CT_MRI_SCHEDULE_STD_MINUTES))
        else:
            schedule_delay = float(rng.normal(STAT_XRAY_SCHEDULE_MEAN_MINUTES, STAT_XRAY_SCHEDULE_STD_MINUTES))
    else:
        if "MRI" in imaging_name:
            schedule_delay = float(rng.normal(ROUTINE_MRI_SCHEDULE_MEAN_MINUTES, ROUTINE_MRI_SCHEDULE_STD_MINUTES))
        elif "CT" in imaging_name:
            schedule_delay = float(rng.normal(ROUTINE_CT_SCHEDULE_MEAN_MINUTES, ROUTINE_CT_SCHEDULE_STD_MINUTES))
        elif "ECHO" in imaging_name or "ULTRASOUND" in imaging_name:
            schedule_delay = float(
                rng.normal(ROUTINE_ECHO_US_SCHEDULE_MEAN_MINUTES, ROUTINE_ECHO_US_SCHEDULE_STD_MINUTES)
            )
        else:
            schedule_delay = float(rng.normal(ROUTINE_XRAY_SCHEDULE_MEAN_MINUTES, ROUTINE_XRAY_SCHEDULE_STD_MINUTES))

    # Weekend: scheduling takes longer
    if weekday >= 5:
        schedule_delay *= IMAGING_WEEKEND_MULTIPLIER
        if "MRI" in imaging_name and order.urgency != "stat":
            schedule_delay += IMAGING_WEEKEND_MRI_MONDAY_DEFER_MINUTES

    # Night: non-urgent deferred to morning
    if (hour >= IMAGING_NIGHT_HOUR_START or hour < IMAGING_NIGHT_HOUR_END) and order.urgency != "stat":
        if hour < IMAGING_NIGHT_HOUR_END:
            schedule_delay += (IMAGING_NIGHT_MORNING_TARGET_HOUR - hour) * 60
        else:
            schedule_delay += (IMAGING_NIGHT_MORNING_TARGET_HOUR + 24 - hour) * 60

    # Reporting delay (radiologist reads and writes report)
    if order.urgency == "stat":
        report_delay = float(rng.normal(STAT_REPORT_MEAN_MINUTES, STAT_REPORT_STD_MINUTES))
    else:
        report_delay = float(rng.normal(ROUTINE_REPORT_MEAN_MINUTES, ROUTINE_REPORT_STD_MINUTES))

    total_delay = max(IMAGING_MIN_TOTAL_DELAY_MINUTES, schedule_delay + report_delay)
    return ordered + timedelta(minutes=total_delay)


# ============================================================
# Hospital-state-aware delay calculation
# ============================================================


def order_resource_type(order: Order) -> str | None:
    """Map an Order to its hospital-state resource key ("lab" / "ct" / "mri" / …).

    Returns None for orders that do not consume a scheduled resource
    (medication, diet, other) — those neither `update_for_time` nor
    `add_to_queue` in the cold path. Single source of truth so both the
    cold path (`calculate_result_time_from_state`) and the F4 cache-hit
    queue-replay path (`replay_order_to_state`) classify orders the same
    way (Issue #761).
    """
    order_type = order.order_type.value
    if order_type == "lab":
        return "lab"
    if order_type == "imaging":
        name_upper = order.display_name.upper()
        if "MRI" in name_upper:
            return "mri"
        if "CT" in name_upper:
            return "ct"
        if "XRAY" in name_upper or "X-RAY" in name_upper or "CHEST" in name_upper:
            return "xray"
        if "ECHO" in name_upper or "ULTRA" in name_upper:
            return "ultrasound"
        return "xray"  # default imaging
    return None


def replay_order_to_state(order: Order, hospital_state: Any, hospital_ops: dict) -> None:
    """Apply an already-resulted order's hospital-state side effects.

    Mirrors the two state mutations `calculate_result_time_from_state`
    performs (`hospital_state.update_for_time(order.ordered_datetime, …)`
    followed by `hospital_state.add_to_queue(resource, …)`), without the
    RNG-driven delay calculation. Used by the F4 cache-hit path
    (`clinosim/simulator/engine.py`) to replay the queue increments a
    cached admission's orders would have produced on the cold path, so
    later unrelated admissions in the same run see the same hospital
    congestion state (Issue #761). No-op for orders with no resource
    (medication / diet / other) and when `hospital_state` is None
    (legacy path).
    """
    if hospital_state is None:
        return
    resource = order_resource_type(order)
    if resource is None:
        return
    hospital_state.update_for_time(order.ordered_datetime, hospital_ops)
    hospital_state.add_to_queue(resource, hospital_ops)


def calculate_result_time_from_state(
    order: Order,
    hospital_state: Any,
    hospital_ops: dict,
    rng: Any,
    *,
    ed_collected: bool = False,
) -> datetime:
    """Calculate result time using hospital operational state.

    Delays emerge from resource utilization and staffing, not hardcoded values.
    Without a hospital state, falls back to the stand-alone timing model of
    the order's kind: imaging orders use the imaging model (scheduling +
    exam + reporting), everything else the lab model (Issue #2202: imaging
    used to get lab turnaround here). Both lab models end in
    ``lab_result_time``: the jittered delay is held at the configured cap,
    then a routine night order waits for the morning run (Issue #4082), unless
    it was collected in the ED phase of a stay admitted through the ED
    (``ed_collected``, Issue #4099). The flag changes no draw.
    """
    if hospital_state is None:
        if order.order_type.value == "imaging":
            return calculate_imaging_result_time(order, rng)
        return calculate_lab_result_time(order, rng, hospital_ops, ed_collected=ed_collected)

    ordered = order.ordered_datetime
    resource = order_resource_type(order)
    if resource is None:
        # Medication, diet, etc. — no result time needed
        return ordered + timedelta(minutes=NONRESULT_ORDER_TRIVIAL_OFFSET_MINUTES)

    # Update hospital state for current time
    hospital_state.update_for_time(ordered, hospital_ops)

    # Calculate delay from state
    delay = hospital_state.calculate_delay(resource, order.urgency, hospital_ops)

    # Add randomness (±20%) before the cap: the jitter spreads the delay, the
    # configured cap still bounds it (Issue #4082).
    delay *= float(1.0 + rng.normal(STATE_DELAY_JITTER_MEAN, STATE_DELAY_JITTER_STD))
    delay = max(STATE_DELAY_FLOOR_MINUTES, delay)

    # Cap, then the night deferral of a routine order to the morning run.
    result_time = lab_result_time(
        order, delay, delay_cap_minutes(resource, order.urgency, hospital_ops), ed_collected=ed_collected
    )

    # The resource is busy until the result is out (Issue #2196: released
    # when the state passes that time, so queues no longer only grow).
    hospital_state.add_to_queue(resource, hospital_ops, until=result_time)

    return result_time
