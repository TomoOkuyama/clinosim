"""Builds the US Core ``MedicationDispense`` resources of one patient's FHIR bundle.

A MedicationDispense records that a pharmacy handed a prescribed medicine to the
patient. After every other resource of a patient's bundle is built and the death
and snapshot gates have run, this module walks the bundle once, adds one
MedicationDispense per fill of each take-home prescription (outpatient visit,
emergency visit or inpatient discharge) and puts the patient-reported adherence
statement on a prescription that a later visit renewed. Working on the
prescriptions that survived the gates means a dispense can only name a request
that is in the export and can never fall after the snapshot day or after death.
It affects only ``MedicationDispense.ndjson`` and the ``extension`` of the
MedicationRequests of a US cohort (JP output is untouched).

What it decides (details in ``medications/README.md``):

* **Which prescriptions are filled**: the take-home ones (ids ``rxdc-`` /
  ``rxopd-``). Inpatient doses are MedicationAdministrations, not dispenses.
* **Fills**: the first fill is picked up on the day the prescription was written
  or a few days later; a share is never picked up (status ``cancelled``, the
  product "was not and will never be picked up" in the FHIR definition). A
  chronic prescription that a later visit renewed is refilled every
  ``daysSupply`` days until the renewal date; a prescription that ended when its
  supply ran out, or an acute course, has no refill.
* **Quantity and days supply**: ``daysSupply`` is the prescription's supply
  duration; ``quantity`` is the dose times the number of whole doses in that
  supply, in the unit of the prescribed dose, and is left out when the dosage
  gives no exact count (as-needed ranges, rates).
* **Adherence**: a renewal visit is where the patient tells how the medicine was
  taken. The rating of the renewed prescription follows the days its picked-up
  fills covered (proportion of days covered, PDC).

Every draw is a hash of the prescription id (``determinism.sha_*``), never the
simulation's random stream, so the output is a pure function of the bundle (the
same options give the same fills) and adding or dropping another prescription
does not change this one's fills.
"""

from __future__ import annotations

import copy
import math
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from clinosim.age_bands import age_in_years
from clinosim.codes.ucum import ucum_quantity
from clinosim.countries import lang_for
from clinosim.country_profile import country_profile
from clinosim.datafiles import load_validated_yaml
from clinosim.determinism import sha_bernoulli, sha_index, sha_weighted_choice
from clinosim.locale.i18n import t
from clinosim.modules.output.fhir_r4.lib.common import system_coding
from clinosim.modules.output.fhir_r4.lib.ids import derive_opaque_id, structural_key_system, wrap_as_identifier
from clinosim.modules.output.fhir_r4.lib.profile_meta import profile_meta
from clinosim.modules.output.fhir_r4.medications.medications import DISCHARGE_RX_ID_PREFIX, OUTPATIENT_RX_ID_PREFIX
from clinosim.next_change import report
from clinosim.timeutil import parse_iso_date, parse_iso_datetime

__all__ = [
    "ADHERENCE_EXTENSION_URL",
    "DISPENSE_ID_PREFIX",
    "adherence_code",
    "build_medication_dispense_resources",
    "pharmacy_organizations",
]

ADHERENCE_EXTENSION_URL = "http://hl7.org/fhir/us/core/StructureDefinition/us-core-medication-adherence"
DISPENSE_ID_PREFIX = "mdsp-"
_DISPENSE_KEY_KIND = "medication-dispense-key"
_TAKE_HOME_PREFIXES = (DISCHARGE_RX_ID_PREFIX, OUTPATIENT_RX_ID_PREFIX)
_CONFIG_YAML = Path(__file__).resolve().parents[1] / "reference_data" / "us-medication-dispense.yaml"
_TZ_TAIL = re.compile(r"(Z|[+-]\d{2}:\d{2})$")

# SNOMED CT codes of the US Core medication adherence value set (VSAC
# 2.16.840.1.113762.1.4.1240.8, expanded on tx.fhir.org): the three the PDC rule chooses between.
_ADHERENCE_GOOD = "182884001"
_ADHERENCE_POOR = "400978007"
_ADHERENCE_NONE = "715036001"
_SNOMED = "snomed-ct"
# SNOMED CT "Patient (person)": the source of the adherence statement is the patient.
_INFORMATION_SOURCE_PATIENT = "116154003"

# Days in one unit of Timing.repeat.periodUnit. A month is taken as 30 days so that a
# 30-day supply of a monthly medicine is exactly one dose.
_PERIOD_UNIT_DAYS = {"d": 1.0, "wk": 7.0, "mo": 30.0}
_PLAIN_REPEAT_KEYS = frozenset({"frequency", "period", "periodUnit"})


class _Pharmacy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    name: str


class _NotPickedUp(BaseModel):
    model_config = ConfigDict(extra="forbid")

    new_start: float
    renewal: float
    age_18_and_under: float


class _MinMax(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min: int
    max: int


class _Fill(BaseModel):
    model_config = ConfigDict(extra="forbid")

    not_picked_up_probability: _NotPickedUp
    child_max_age_years: int
    refill_not_picked_up_probability: float
    refills_authorized: int
    first_fill_delay_days: dict[int, float]
    refill_delay_days: dict[int, float]
    first_fill_handover_minutes: _MinMax
    pickup_hour: _MinMax
    prepared_minutes_before_handover: int


class _Adherence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pdc_threshold: float


class _Config(BaseModel):
    """Shape of ``reference_data/us-medication-dispense.yaml``."""

    model_config = ConfigDict(extra="forbid")

    pharmacies: list[_Pharmacy]
    fill: _Fill
    adherence: _Adherence


@cache
def _config() -> _Config:
    """The dispense settings, shape-checked once at first use."""
    return _Config.model_validate(load_validated_yaml(_CONFIG_YAML, _Config))


def pharmacy_organizations() -> list[tuple[str, str]]:
    """``(Organization id, name)`` of every synthetic pharmacy, in file order."""
    return [(f"pharmacy-{p.key}", p.name) for p in _config().pharmacies]


def adherence_code(*, covered_days: int, period_days: int, picked_up: int) -> str:
    """SNOMED CT adherence code of a renewed prescription from its fills.

    Args:
        covered_days: days between the prescription and its renewal on which the
            patient had medicine from a fill that was picked up.
        period_days: days between the prescription and its renewal.
        picked_up: number of fills that were picked up.

    Returns:
        "Does not take medication" when no fill was picked up; "Drug compliance
        good" when the proportion of days covered (PDC) reaches the threshold of
        the settings file (80 %, the Pharmacy Quality Alliance convention);
        "Drug compliance poor" otherwise.
    """
    if picked_up <= 0:
        return _ADHERENCE_NONE
    if period_days > 0 and covered_days / period_days >= _config().adherence.pdc_threshold:
        return _ADHERENCE_GOOD
    return _ADHERENCE_POOR


def _supply_days(mr: dict) -> int | None:
    value = ((mr.get("dispenseRequest") or {}).get("expectedSupplyDuration") or {}).get("value")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    return int(value)


def _whole_or_float(value: float) -> int | float:
    rounded = round(value, 3)
    return int(rounded) if rounded == int(rounded) else rounded


def _quantity(mr: dict, days: int | None) -> dict[str, Any] | None:
    """The amount to dispense: the prescribed dose times the whole doses in ``days``
    days, in the dose's unit; ``None`` when the dosage gives no exact count."""
    if days is None:
        return None
    dosage = (mr.get("dosageInstruction") or [{}])[0]
    dose = ((dosage.get("doseAndRate") or [{}])[0] or {}).get("doseQuantity") or {}
    repeat = (dosage.get("timing") or {}).get("repeat") or {}
    value = dose.get("value")
    if not isinstance(value, (int, float)) or value <= 0 or not (set(repeat) <= _PLAIN_REPEAT_KEYS):
        return None
    frequency, period = repeat.get("frequency"), repeat.get("period")
    unit_days = _PERIOD_UNIT_DAYS.get(str(repeat.get("periodUnit")))
    if not frequency or not period or unit_days is None or not dose.get("unit"):
        return None
    doses = math.floor(frequency * days / (period * unit_days))
    if doses < 1:
        return None
    out = {k: dose[k] for k in ("system", "unit", "code") if k in dose}
    return {"value": _whole_or_float(value * doses), **out}


def _is_chronic(mr: dict) -> bool:
    codings = (mr.get("courseOfTherapyType") or {}).get("coding") or [{}]
    return codings[0].get("code") == "continuous"


@dataclass(frozen=True)
class _Plan:
    """One fill of a prescription: when it was prepared, whether and when it was handed over."""

    number: int
    prepared: datetime
    handed_over: datetime | None


def _stamp(moment: datetime, tz: str) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%S") + tz


def _plan_fills(
    mr: dict,
    mr_id: str,
    authored: datetime,
    *,
    age: int | None,
    snapshot_end: datetime | None,
    death: date | None,
    patient_key: str = "",
) -> list[_Plan]:
    """The fills of one prescription, first fill first (see the module docstring)."""
    cfg = _config().fill
    days = _supply_days(mr)
    end = parse_iso_date(((mr.get("dispenseRequest") or {}).get("validityPeriod") or {}).get("end"))
    salt = f"medication-dispense|{mr_id}"
    prepare = timedelta(minutes=cfg.prepared_minutes_before_handover)

    def before_limits(moment: datetime) -> bool:
        day = moment.date()
        return (
            (snapshot_end is None or moment <= snapshot_end)
            and (end is None or day < end)
            and (death is None or day < death)
        )

    # First fill: collected 30 to 360 minutes after the prescription, plus the delay in days.
    probabilities = cfg.not_picked_up_probability
    if age is not None and age <= cfg.child_max_age_years:
        miss = probabilities.age_18_and_under
    elif mr.get("priorPrescription"):
        miss = probabilities.renewal
    else:
        miss = probabilities.new_start
    minutes = cfg.first_fill_handover_minutes
    after = timedelta(minutes=minutes.min + sha_index(f"{salt}|0|minutes", minutes.max - minutes.min + 1))
    delays = cfg.first_fill_delay_days
    delay = int(sha_weighted_choice(f"{salt}|0|delay", tuple(str(d) for d in delays), tuple(delays.values())))
    planned = authored + after + timedelta(days=delay)
    if not before_limits(planned):
        if snapshot_end is not None and planned > snapshot_end:
            report(patient_key, planned)  # the delayed collection shows once the end date reaches it
        planned = authored + after
    if snapshot_end is not None:
        if planned > snapshot_end:
            report(patient_key, snapshot_end)  # held at the end date, so it moves with it
        planned = min(planned, snapshot_end)
    if death is not None and planned.date() >= death:
        return []
    picked_up = not sha_bernoulli(f"{salt}|0|miss", miss)
    plans = [_Plan(number=0, prepared=planned - prepare, handed_over=planned if picked_up else None)]

    # Refills: only against a prescription that a later visit renewed (it has an end date), only
    # for a chronic course and only after a first fill that was picked up.
    if not picked_up or days is None or end is None or not _is_chronic(mr):
        return plans
    hours = cfg.pickup_hour
    refill_delays = cfg.refill_delay_days
    for k in range(1, cfg.refills_authorized + 1):
        due = authored.date() + timedelta(days=k * days)
        if due >= end or (death is not None and due >= death):
            break
        if snapshot_end is not None and due > snapshot_end.date():
            report(patient_key, due)
            break
        hour = hours.min + sha_index(f"{salt}|{k}|hour", hours.max - hours.min + 1)
        clock = timedelta(hours=hour, minutes=sha_index(f"{salt}|{k}|minute", 60))
        wait = int(
            sha_weighted_choice(
                f"{salt}|{k}|delay", tuple(str(d) for d in refill_delays), tuple(refill_delays.values())
            )
        )
        moment = datetime.combine(due + timedelta(days=wait), datetime.min.time(), authored.tzinfo) + clock
        if not before_limits(moment):
            if snapshot_end is not None and moment > snapshot_end:
                report(patient_key, moment)
            moment = datetime.combine(due, datetime.min.time(), authored.tzinfo) + clock
        plans.append(
            _Plan(
                number=k,
                prepared=moment - prepare,
                handed_over=None if sha_bernoulli(f"{salt}|{k}|miss", cfg.refill_not_picked_up_probability) else moment,
            )
        )
    return plans


def _dispense(
    mr: dict, mr_id: str, plan: _Plan, *, days: int | None, pharmacy: str, tz: str, country: str
) -> dict[str, Any]:
    lang = lang_for(country)
    first = plan.number == 0
    resource: dict[str, Any] = {
        "resourceType": "MedicationDispense",
        "id": derive_opaque_id(DISPENSE_ID_PREFIX, f"{mr_id}-{plan.number:02d}"),
        **profile_meta("MedicationDispense", country, "us_core"),
        "identifier": [
            wrap_as_identifier(f"{mr_id}-{plan.number:02d}", structural_key_system(_DISPENSE_KEY_KIND)),
        ],
        "status": "completed" if plan.handed_over else "cancelled",
    }
    if not plan.handed_over:
        resource["statusReasonCodeableConcept"] = {"text": t("medication_dispense_fhir.not_picked_up", lang)}
    resource["medicationCodeableConcept"] = copy.deepcopy(mr["medicationCodeableConcept"])
    resource["subject"] = dict(mr["subject"])
    if first and mr.get("encounter"):
        resource["context"] = dict(mr["encounter"])
    resource["performer"] = [{"actor": {"reference": pharmacy}}]
    resource["authorizingPrescription"] = [{"reference": f"MedicationRequest/{mr_id}"}]
    resource["type"] = {"coding": [system_coding("hl7-v3-actcode", "FF" if first else "RF", lang)]}
    quantity = _quantity(mr, days)
    if quantity:
        resource["quantity"] = quantity
    if days is not None:
        resource["daysSupply"] = ucum_quantity(days, "d")
    resource["whenPrepared"] = _stamp(plan.prepared, tz)
    if plan.handed_over:
        resource["whenHandedOver"] = _stamp(plan.handed_over, tz)
    if mr.get("dosageInstruction"):
        resource["dosageInstruction"] = copy.deepcopy(mr["dosageInstruction"])
    return resource


def _adherence_extension(
    mr: dict, plans: list[_Plan], days: int | None, authored: datetime, country: str
) -> dict[str, Any] | None:
    """The patient-reported adherence of a prescription the next visit renewed, else ``None``.

    The renewal visit is the day the prescription ends (``dispenseRequest.validityPeriod.end``);
    a prescription that ended exactly when its supply ran out was not renewed and states nothing.
    """
    end = parse_iso_date(((mr.get("dispenseRequest") or {}).get("validityPeriod") or {}).get("end"))
    if end is None or days is None or mr.get("status") != "completed":
        return None
    start = authored.date()
    period = (end - start).days
    if period <= 0 or end == start + timedelta(days=days):
        return None
    covered: set[date] = set()
    picked_up = 0
    for plan in plans:
        if plan.handed_over is None:
            continue
        picked_up += 1
        first_day = plan.handed_over.date()
        covered.update(
            first_day + timedelta(days=i) for i in range(days) if start <= first_day + timedelta(days=i) < end
        )
    code = adherence_code(covered_days=len(covered), period_days=period, picked_up=picked_up)
    lang = lang_for(country)
    return {
        "url": ADHERENCE_EXTENSION_URL,
        "extension": [
            {
                "url": "medicationAdherence",
                "valueCodeableConcept": {"coding": [system_coding(_SNOMED, code, lang)]},
            },
            {"url": "dateAsserted", "valueDateTime": end.isoformat()},
            {
                "url": "informationSource",
                "valueCodeableConcept": {"coding": [system_coding(_SNOMED, _INFORMATION_SOURCE_PATIENT, lang)]},
            },
        ],
    }


def build_medication_dispense_resources(
    entries: list[dict],
    *,
    country: str,
    snapshot_date: str | None,
    death_date: str | None = None,
    patient_key: str = "",
) -> list[dict]:
    """The MedicationDispense resources of one patient's bundle ``entries``.

    Args:
        entries: the Bundle entries after the death and snapshot gates.
        country: the export country; only a country that applies US Core gets dispenses.
        snapshot_date: ``YYYY-MM-DD`` end of the export; no fill is handed over after the end of that day.
        death_date: ``YYYY-MM-DD`` of the patient's death, if any; no fill is handed over on or after it.
        patient_key: the patient's CIF id, under which a fill not yet due is reported as a next change.

    Returns:
        The new resources, prescription by prescription in bundle order. A
        MedicationRequest of ``entries`` that a later visit renewed gets the
        US Core medication adherence extension in place (a side effect).
    """
    if not country_profile(country).uses("us_core"):
        return []
    births = {
        r.get("id"): r.get("birthDate")
        for e in entries
        if isinstance(r := e.get("resource"), dict) and r.get("resourceType") == "Patient"
    }
    pharmacies = pharmacy_organizations()
    death = parse_iso_date(death_date)
    snapshot_day = parse_iso_date(snapshot_date)
    out: list[dict] = []
    seen: set[str] = set()
    for e in entries:
        mr = e.get("resource")
        if not isinstance(mr, dict) or mr.get("resourceType") != "MedicationRequest":
            continue
        mr_id = str(mr.get("id") or "")
        authored_raw = str(mr.get("authoredOn") or "")
        authored = parse_iso_datetime(authored_raw)
        patient_ref = str((mr.get("subject") or {}).get("reference") or "")
        if (
            not mr_id.startswith(_TAKE_HOME_PREFIXES)
            or mr_id in seen
            or authored is None
            or not patient_ref
            or not mr.get("medicationCodeableConcept")
        ):
            continue
        seen.add(mr_id)
        patient_id = patient_ref.split("/")[-1]
        tz_match = _TZ_TAIL.search(authored_raw)
        tz = tz_match.group(1) if tz_match else ""
        snapshot_end = (
            datetime.combine(snapshot_day, datetime.max.time().replace(microsecond=0), authored.tzinfo)
            if snapshot_day
            else None
        )
        plans = _plan_fills(
            mr,
            mr_id,
            authored,
            age=age_in_years(births.get(patient_id), authored.date()),
            snapshot_end=snapshot_end,
            death=death,
            patient_key=patient_key,
        )
        days = _supply_days(mr)
        pharmacy = (
            f"Organization/{pharmacies[sha_index(f'medication-dispense|pharmacy|{patient_id}', len(pharmacies))][0]}"
        )
        out.extend(_dispense(mr, mr_id, p, days=days, pharmacy=pharmacy, tz=tz, country=country) for p in plans)
        extension = _adherence_extension(mr, plans, days, authored, country)
        if extension:
            mr.setdefault("extension", []).append(extension)
    return out
