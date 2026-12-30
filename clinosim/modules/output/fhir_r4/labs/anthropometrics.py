"""Builds the body-measurement FHIR Observations (height, weight, BMI and, for children aged three or less, head
circumference) of every encounter.

One Observation is built per patient, encounter and measurement, coded with LOINC and UCUM units (cm, kg, kg/m2), so
weight-based dose checks, BMI statistics and growth charts have data.

Emits body-measurement Observations — height, weight, BMI, and (for
patients aged ≤ 3 y) head-circumference — on every encounter. Prior
to Issue #946 not a single anthropometric was emitted anywhere in the
generator output; downstream weight-based drug-dose verification, BMI
analytics, and pediatric growth-chart consumers all had zero data.

## Emit shape

One Observation per (patient, encounter, measurement). All four
observations share the following FHIR shape:

- `category = vital-signs` (per HL7 v3-ObservationCategory) — matches
  the sibling HR / SpO2 / temperature vitals emit path.
- `code.coding[0].system = LOINC`.
- `valueQuantity` with UCUM unit (`cm`, `kg`, `kg/m2`).
- `subject` → Patient reference, `encounter` → Encounter reference.
- `effectiveDateTime` = encounter admission datetime.
- Deterministic `id` derived from encounter id + measurement suffix
  (same opaque-id contract as sibling vital-sign builders).

## Value derivation

The values come from
:func:`clinosim.modules.population.encounter_anthropometry.encounter_anthropometrics`
— the one derivation shared with weight-based dosing (Issue #2990), which
documents the adult / pediatric growth-percentile model and its
RNG-neutral (SHA256-keyed) noise.

Background: see Issue #946 for the discussion behind this module.
"""

from __future__ import annotations

from typing import Any

from clinosim.codes import display as registry_display
from clinosim.codes import get_system_uri
from clinosim.codes.loinc import loinc_for
from clinosim.codes.ucum import ucum_quantity
from clinosim.countries import lang_for
from clinosim.fired_counters import count
from clinosim.locale.i18n import t
from clinosim.modules._shared import get_attr_or_key
from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
from clinosim.modules.output.fhir_r4.encounters.encounter import encounter_ref
from clinosim.modules.output.fhir_r4.lib.common import dual_slot_concept
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.ed_reattribution import vital_sign_encounter_id
from clinosim.modules.output.fhir_r4.lib.fhir_time import to_fhir_datetime
from clinosim.modules.output.fhir_r4.lib.ids import (
    derive_opaque_id,
    structural_key_system,
    wrap_as_identifier,
)
from clinosim.modules.output.fhir_r4.lib.profile_meta import vital_sign_profile_meta
from clinosim.modules.population.encounter_anthropometry import (
    age_at_measurement,
    encounter_anthropometrics,
    parse_encounter_datetime,
)

# ---------------------------------------------------------------------------
# LOINC + display metadata for the four emitted body measurements.
# ---------------------------------------------------------------------------

LOINC_BODY_HEIGHT = loinc_for("anthropometric", "body_height")
LOINC_BODY_WEIGHT = loinc_for("anthropometric", "body_weight")
LOINC_HEAD_CIRCUMFERENCE = loinc_for("anthropometric", "head_circumference")
LOINC_BMI = loinc_for("anthropometric", "bmi")

# ``code.text`` label of each measurement, in the output language
# (``fhir_obs_text.<key>``, narrative_phrases.yaml; Issue #3180).
_LABEL_KEY = {
    LOINC_BODY_HEIGHT: "fhir_obs_text.body_height",
    LOINC_BODY_WEIGHT: "fhir_obs_text.body_weight",
    LOINC_HEAD_CIRCUMFERENCE: "fhir_obs_text.head_circumference",
    LOINC_BMI: "fhir_obs_text.bmi",
}
_UNIT_UCUM = {
    LOINC_BODY_HEIGHT: "cm",
    LOINC_BODY_WEIGHT: "kg",
    LOINC_HEAD_CIRCUMFERENCE: "cm",
    LOINC_BMI: "kg/m2",
}

# ---------------------------------------------------------------------------
# Opaque id resolver (matches sibling vs-* / blood-* pattern).
# ---------------------------------------------------------------------------

ANTHROPOMETRIC_OBSERVATION_ID_PREFIX = "anthro-"
ANTHROPOMETRIC_OBSERVATION_KEY_SYSTEM = structural_key_system("anthropometric-observation-key")


def _resolve_anthropometric_id(structural_key: str) -> str:
    """FHIR id for one anthropometric Observation.

    Structural key body: ``{encounter_id or patient_id}-{suffix}`` where
    suffix ∈ ``{height, weight, bmi, hc}``. Preserved on
    ``Observation.identifier[]`` for round-trip.
    """
    return derive_opaque_id(ANTHROPOMETRIC_OBSERVATION_ID_PREFIX, structural_key)


# ---------------------------------------------------------------------------
# Observation resource builder.
# ---------------------------------------------------------------------------


def _build_one_observation(
    loinc: str,
    value: float,
    patient_id: str,
    encounter_id: str,
    effective_dt: str,
    country: str,
    suffix: str,
    performer_id: str = "",
) -> dict[str, Any]:
    """Assemble one FHIR anthropometric Observation resource."""
    display = t(_LABEL_KEY[loinc], lang_for(country))
    unit = _UNIT_UCUM[loinc]
    structural_key = f"{encounter_id or patient_id}-{suffix}"
    obs: dict[str, Any] = {
        "resourceType": "Observation",
        "id": _resolve_anthropometric_id(structural_key),
        "identifier": [wrap_as_identifier(structural_key, ANTHROPOMETRIC_OBSERVATION_KEY_SYSTEM)],
        **vital_sign_profile_meta(loinc, country),
        "status": "final",
        "category": [dual_slot_concept("hl7-observation-category", "vital-signs", lang_for(country))],
        "code": {
            "coding": [
                {
                    "system": get_system_uri("loinc"),
                    "code": loinc,
                    # Issue #3127: the LOINC display; the label is text.
                    "display": registry_display("loinc", loinc, "en") or t(_LABEL_KEY[loinc], "en"),
                }
            ],
            "text": display,
        },
        "subject": patient_ref(patient_id),
        "valueQuantity": ucum_quantity(value, unit),
    }
    if effective_dt:
        obs["effectiveDateTime"] = effective_dt
    if encounter_id:
        obs["encounter"] = encounter_ref(encounter_id)
    if performer_id:
        obs["performer"] = [{"reference": f"Practitioner/{performer_id}"}]
    return obs


# The lab name of an encounter result that reports the same measurement as
# an anthropometric Observation (Issue #3167): the health-checkup BMI result
# is the checkup encounter's BMI, so the encounter charts no second one.
_RESULT_LAB_NAME = {"bmi": "BMI"}


def build_anthropometric_observations(
    patient_data: dict,
    encounter: dict,
    country: str,
    reported: frozenset[str] = frozenset(),
    performer_id: str = "",
) -> list[dict[str, Any]]:
    """Return a list of body-height / body-weight / BMI [ / head-circ]
    Observation resources for one encounter. Empty list if the patient
    lacks a usable date_of_birth. A measurement whose lab name is in
    ``reported`` (the encounter's own results report it) is left out. Each
    Observation names ``performer_id`` as its performer (Issue #4825).
    """
    patient_id = str(patient_data.get("patient_id", "") or "")
    encounter_id = str(get_attr_or_key(encounter, "encounter_id", "") or "")

    raw_dt = get_attr_or_key(encounter, "admission_datetime", None)
    enc_dt = parse_encounter_datetime(raw_dt)
    count("anthropometry.fhir.encounter_datetime_parsed", when=enc_dt is not None)
    age_years, _ = age_at_measurement(patient_data, raw_dt)
    values = encounter_anthropometrics(patient_data, encounter_id, raw_dt, country)

    effective_dt = to_fhir_datetime(enc_dt.isoformat()) if enc_dt else ""

    out: list[dict[str, Any]] = []
    out.append(
        _build_one_observation(
            LOINC_BODY_HEIGHT,
            values["height_cm"],
            patient_id,
            encounter_id,
            effective_dt,
            country,
            "height",
            performer_id,
        )
    )
    out.append(
        _build_one_observation(
            LOINC_BODY_WEIGHT,
            values["weight_kg"],
            patient_id,
            encounter_id,
            effective_dt,
            country,
            "weight",
            performer_id,
        )
    )
    # Issue #1322: BMI is not a valid metric under age 2 (WHO / AAP: use
    # weight-for-length percentile instead). Suppress the BMI Observation
    # for infants; height + weight alone suffice for growth analytics.
    if age_years >= 2 and _RESULT_LAB_NAME["bmi"] not in reported:
        out.append(
            _build_one_observation(
                LOINC_BMI, values["bmi"], patient_id, encounter_id, effective_dt, country, "bmi", performer_id
            )
        )
    if "head_circumference_cm" in values:
        out.append(
            _build_one_observation(
                LOINC_HEAD_CIRCUMFERENCE,
                values["head_circumference_cm"],
                patient_id,
                encounter_id,
                effective_dt,
                country,
                "hc",
                performer_id,
            )
        )
    return out


def _performer_by_encounter(ctx: BundleContext) -> dict[str, str]:
    """The practitioner who measured each encounter's body measurements (Issue #4825).

    The nurse who took the encounter's first vital-sign set (the measurements
    are charted at the same visit, ``measured_by``), else the encounter's
    attending physician. An encounter with neither has no performer.
    """
    out: dict[str, str] = {}
    sets = sorted(
        ctx.record.get("vital_signs", []) or [], key=lambda vs: str(get_attr_or_key(vs, "recorded_datetime", "") or "")
    )
    for vs in sets:
        nurse = str(get_attr_or_key(vs, "measured_by", "") or "")
        enc_id = vital_sign_encounter_id(vs, ctx)
        if nurse and enc_id:
            out.setdefault(enc_id, nurse)
    for enc in ctx.record.get("encounters", []) or []:
        enc_id = str(get_attr_or_key(enc, "encounter_id", "") or "")
        attending = str(get_attr_or_key(enc, "attending_physician_id", "") or "")
        if enc_id and attending:
            out.setdefault(enc_id, attending)
    return out


def _bb_anthropometrics(ctx: BundleContext) -> list[dict]:
    """Bundle builder: emit height / weight / BMI (+ head-circ if pediatric)
    for every encounter in the record.

    Registered in ``_BUNDLE_BUILDERS`` next to ``_bb_vitals``.
    """
    out: list[dict] = []
    encounters = ctx.record.get("encounters", []) or []
    patient_data = ctx.patient_data or {}
    # Lab names of each encounter's results (Issue #3167).
    reported: dict[str, set[str]] = {}
    for order in ctx.record.get("orders", []) or []:
        result = get_attr_or_key(order, "result", None)
        lab_name = get_attr_or_key(result, "lab_name", "") if result else ""
        if lab_name:
            reported.setdefault(str(get_attr_or_key(order, "encounter_id", "") or ""), set()).add(str(lab_name))
    performers = _performer_by_encounter(ctx)
    for enc in encounters:
        enc_dict = (
            enc
            if isinstance(enc, dict)
            else {
                "encounter_id": getattr(enc, "encounter_id", ""),
                "admission_datetime": getattr(enc, "admission_datetime", None),
            }
        )
        enc_id = str(enc_dict.get("encounter_id", "") or "")
        out.extend(
            build_anthropometric_observations(
                patient_data, enc_dict, ctx.country, frozenset(reported.get(enc_id, ())), performers.get(enc_id, "")
            )
        )
    return out
