"""Decides when a urinary or central venous catheter is placed and when its indication ends: it is
removed after the operation for a post-operative catheter, after the minimum dwell for strict
intake and output or haemodynamic monitoring, and only once the patient needs no ICU-level care; a
catheter whose indication never ends is removed on the discharge date. Values and sources are in
device_removal.yaml. It sets device dates and draws no random number.

A urinary or central venous catheter is placed by an insertion procedure or a
catheter order (an ICU device with neither: on the ICU transfer day) and is
removed on the first day its indication has ended: after the operation for a
post-operative catheter, after the minimum dwell for strict intake and output
monitoring or haemodynamic monitoring, and in each case only once the patient
needs no ICU-level care (``critical_care.escalation.icu_escalation_needed``). A catheter
whose indication never ends is removed on the discharge date. Values and
sources live in ``reference_data/device_removal.yaml``. Everything here is
RNG-free.

See Issue #3516.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from clinosim.codes.snomed_concepts import SURGICAL_PROCEDURE
from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count
from clinosim.modules._shared import get_attr_or_key as _get


class IndicationRule(BaseModel):
    """One reason a device stays and when it ends."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    when: Literal["always", "surgery_in_stay"]
    anchor: Literal["placement", "last_surgery"]
    days_after_anchor: int = Field(ge=0)
    stable_consecutive_days: int = Field(ge=1)


class DeviceKindRule(BaseModel):
    """Placement events and indications of one device type."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    # Empty for a device placed by its own rule (non-invasive ventilation, Issue #3705).
    procedure_types: tuple[str, ...]
    order_patterns: tuple[str, ...]
    indications: dict[str, IndicationRule]

    @field_validator("procedure_types")
    @classmethod
    def _catalog_procedures(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        from clinosim.codes.procedures import catalog_procedure_types

        unknown = sorted(set(v) - catalog_procedure_types())
        if unknown:
            raise ValueError(f"procedure types {unknown} are not in the procedure catalog")
        return v

    @field_validator("order_patterns")
    @classmethod
    def _compiles(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        for pattern in v:
            re.compile(pattern)
        return v


class DeviceRemovalRules(BaseModel):
    """Schema of ``reference_data/device_removal.yaml`` (Issue #3516)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kinds: dict[str, DeviceKindRule] = Field(min_length=1)

    @field_validator("kinds")
    @classmethod
    def _device_types(cls, v: dict[str, DeviceKindRule]) -> dict[str, DeviceKindRule]:
        from clinosim.modules.device.engine import load_devices_config

        unknown = sorted(set(v) - set(load_devices_config()["devices"]))
        if unknown:
            raise ValueError(f"device types {unknown} are not in devices.yaml")
        return v


@cache
def load_device_removal_rules() -> DeviceRemovalRules:
    """The validated catheter placement and removal rules."""
    return DeviceRemovalRules.model_validate(
        load_data_yaml(Path(__file__).resolve().parent / "reference_data" / "device_removal.yaml")
    )


def to_date(value: Any) -> date | None:
    """The calendar date of a ``datetime``, a ``date`` or an ISO text; ``None`` when it is none of them."""
    from clinosim.timeutil import parse_iso_datetime

    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    parsed = parse_iso_datetime(value, lenient=True)
    return parsed.date() if parsed is not None else None


def placing_date(rule: DeviceKindRule, record: Any, encounter: Any) -> date | None:
    """Date of the earliest insertion procedure or catheter order of the
    encounter, ``None`` when there is none."""
    enc_id = str(_get(encounter, "encounter_id", "") or "")
    dates: list[date] = []
    for p in _get(record, "procedures", []) or []:
        if str(_get(p, "encounter_id", "") or "") == enc_id and _get(p, "procedure_type", "") in rule.procedure_types:
            if (d := to_date(_get(p, "start_datetime", None))) is not None:
                dates.append(d)
    patterns = [re.compile(p, re.IGNORECASE) for p in rule.order_patterns]
    if patterns:
        for o in _get(record, "orders", []) or []:
            if str(_get(o, "encounter_id", "") or "") != enc_id or str(_get(o, "status", "") or "") == "cancelled":
                continue
            text = f"{_get(o, 'display_name', '')} {_get(o, 'order_code', '')}"
            if any(p.search(text) for p in patterns) and (d := to_date(_get(o, "ordered_datetime", None))) is not None:
                dates.append(d)
    count("device.placing_date.found", when=bool(dates))
    return min(dates) if dates else None


def surgery_dates(record: Any, encounter: Any) -> list[date]:
    """Dates of the surgical procedures of the encounter."""
    enc_id = str(_get(encounter, "encounter_id", "") or "")
    out: list[date] = []
    for p in _get(record, "procedures", []) or []:
        if str(_get(p, "encounter_id", "") or "") == enc_id and _get(p, "category_code", "") == SURGICAL_PROCEDURE:
            if (d := to_date(_get(p, "start_datetime", None))) is not None:
                out.append(d)
    count("device.surgery_dates.found", len(out))
    return out


def removal_date(
    rule: DeviceKindRule,
    *,
    placed: date,
    admitted: date,
    discharged: date | None,
    states: Sequence[Any],
    operations: Sequence[date],
) -> tuple[date | None, str]:
    """``(removal date, indication)`` of a device placed on ``placed``.

    The indication is the first of the rule's whose condition holds; the
    device is removed on the first day on or after its end that the patient
    needed no ICU-level care for the required run of days, clipped to the
    discharge date (``None`` while the stay is open). A device type without
    indications is removed at discharge."""
    from clinosim.modules.critical_care.escalation import is_icu_escalation_needed

    for name, ind in rule.indications.items():
        if ind.when == "surgery_in_stay" and not operations:
            continue
        anchor = placed if ind.anchor == "placement" else max(operations)
        if discharged is None:
            # An ongoing stay keeps its device open: the simulated days past
            # the snapshot are not part of the record (as for its orders).
            count("device.removal_date.open_stay")
            return None, name
        day = max(placed, anchor + timedelta(days=ind.days_after_anchor))
        while day <= discharged:
            run = [(day + timedelta(days=k) - admitted).days for k in range(ind.stable_consecutive_days)]
            if all(0 <= i < len(states) and not is_icu_escalation_needed(states[i]) for i in run):
                count("device.removal_date.by_indication")
                return day, name
            day += timedelta(days=1)
        count("device.removal_date.clipped_to_discharge")
        return discharged, name
    count("device.removal_date.at_discharge")
    return discharged, ""


def _off_device_date(record: Any, encounter: Any, device: str) -> date | None:
    """Date of the first reading of the encounter after the last one that carries
    ``device`` as its oxygen delivery device; ``None`` when the encounter has no such
    reading or none after it (the device then stays until the discharge or death).
    RNG-free."""
    from clinosim.timeutil import parse_iso_datetime

    enc_id = str(_get(encounter, "encounter_id", "") or "")
    admitted = parse_iso_datetime(_get(encounter, "admission_datetime", None), lenient=True)
    discharged = parse_iso_datetime(_get(encounter, "discharge_datetime", None), lenient=True)
    timed: list[tuple[datetime, bool]] = []
    for v in _get(record, "vital_signs", []) or []:
        ts = _get(v, "recorded_datetime", None)
        when = ts if isinstance(ts, datetime) else parse_iso_datetime(ts, lenient=True)
        # A stored reading carries no encounter id: it belongs to the
        # encounter whose stay it falls in.
        v_enc = str(_get(v, "encounter_id", "") or "")
        if v_enc:
            if v_enc != enc_id:
                continue
        elif (
            when is None or (admitted is not None and when < admitted) or (discharged is not None and when > discharged)
        ):
            continue
        if when is not None and _get(v, "spo2", None) is not None:
            timed.append((when, str(_get(v, "oxygen_delivery_device", "") or "") == device))
    timed.sort(key=lambda x: x[0])
    last_vent = max((i for i, (_, vent) in enumerate(timed) if vent), default=None)
    if last_vent is None or last_vent + 1 >= len(timed):
        return None
    return timed[last_vent + 1][0].date()


def extubation_date(record: Any, encounter: Any) -> date | None:
    """Date the patient came off the ventilator (Issue #3535): the date of the
    first reading of the encounter after the last ventilated one; ``None``
    when the encounter has no ventilated reading or none after it (the
    ventilator then stays until the discharge or death). RNG-free."""
    from clinosim.modules.critical_care.oxygen_course import load_oxygen_course_rules

    off = _off_device_date(record, encounter, load_oxygen_course_rules().ventilation.device)
    count("device.extubation_date.found", when=off is not None)
    return off


def noninvasive_ventilation_dates(record: Any, encounter: Any) -> tuple[date, date | None] | None:
    """(first date, removal date) of the encounter's non-invasive ventilation
    (Issue #3705): the date of the first reading that carries the NIV device and the
    date of the first reading after the last one (``None``: still on NIV at the
    discharge or death). ``None`` when no reading carries the device. RNG-free."""
    from clinosim.modules.critical_care.oxygen_course import load_oxygen_course_rules
    from clinosim.timeutil import parse_iso_datetime

    device = load_oxygen_course_rules().niv.device
    enc_id = str(_get(encounter, "encounter_id", "") or "")
    first_datetime: datetime | None = None
    for v in _get(record, "vital_signs", []) or []:
        if str(_get(v, "oxygen_delivery_device", "") or "") != device:
            continue
        if str(_get(v, "encounter_id", "") or "") not in ("", enc_id):
            continue
        ts = _get(v, "recorded_datetime", None)
        when = ts if isinstance(ts, datetime) else parse_iso_datetime(ts, lenient=True)
        if when is not None and (first_datetime is None or when < first_datetime):
            first_datetime = when
    if first_datetime is None:
        return None
    count("device.niv_dates.found")
    return first_datetime.date(), _off_device_date(record, encounter, device)
