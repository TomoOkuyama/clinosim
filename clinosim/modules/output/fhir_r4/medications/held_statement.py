"""Builds the FHIR MedicationStatement of a home medication that a discharge held, because such a drug is not on the
discharge prescription and no MedicationRequest states it.

One statement is built per hold: an open hold is `on-hold` with the hold date and reason in the country's language,
a hold that ended because the drug was restarted at a visit or on a later prescription is `active` again, and one
that ended because another drug replaced it is `stopped`. No random
numbers are drawn.

A home medication a discharge held (``PersonRecord.held_medications``,
Issue #4243) is not on the discharge prescription, so no MedicationRequest
states it. The R4 resource for "the patient is / is not taking" is
``MedicationStatement``, whose ``medication-statement-status`` value set has
``on-hold``: "Actions implied by the statement have been temporarily halted,
but are expected to continue later."

One statement per hold, built from the hold the record carries; it draws no
randomness.

* An open hold (no ``hold_end_date`` as of the snapshot) is ``on-hold`` with
  ``effectivePeriod.start`` the hold date and ``statusReason.text`` the hold
  reason in the country's language.
* A hold that ended (``hold_end_date``: an outpatient visit restarted the drug, or a
  later discharge prescription carries it) is ``active`` again, with
  ``effectivePeriod.start`` the day it is taken again and a note that states
  the hold it closed. ``statusReason`` is not used for it (the R4 definition
  limits it to the "exception" statuses).
* A hold that ended as ``replaced`` (Issue #4764: the patient takes a drug that
  must not be combined with it) is ``stopped``, from the hold date to the day
  that was decided.

The statement is emitted once, from the record of the stay that held the drug
(``context`` is that Encounter). The US statement is base R4 (US Core 9.0.0
defines no MedicationStatement profile). The JP statement claims
``JP_MedicationStatement`` (JP Core 1.2.0) and is standalone: JP-CLINS 1.13.0
has no MedicationStatement profile and the eCS discharge-summary Composition
takes only ``JP_MedicationRequest_eCS`` in its medication sections, so it is
not referenced from any Composition.

Background: see Issue #4352 for the discussion behind this module.
"""

from __future__ import annotations

from typing import Any

from clinosim.codes.drugs import drug_key
from clinosim.countries import country_code as _country_code
from clinosim.countries import lang_for
from clinosim.fired_counters import count
from clinosim.locale.i18n import t
from clinosim.locale.localized import localized
from clinosim.modules._shared import get_attr_or_key
from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
from clinosim.modules.output.fhir_r4.encounters.encounter import encounter_ref
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.ids import derive_opaque_id, structural_key_system, wrap_as_identifier
from clinosim.modules.output.fhir_r4.lib.profile_meta import profile_meta
from clinosim.modules.output.fhir_r4.medications.medications import (
    _build_discharge_rx_dosage,
    _resolve_medication_concept,
)
from clinosim.next_change import report
from clinosim.types.patient import LOGGED_REASON_HOLD_REASONS

HELD_MEDICATION_ID_PREFIX = "mst-"
HELD_MEDICATION_KEY_SYSTEM = structural_key_system("held-medication-key")

STATUS_ON_HOLD = "on-hold"
STATUS_ACTIVE = "active"
STATUS_STOPPED = "stopped"
# ``HeldMedication.outcome`` of a hold that ended without the drug being taken again (Issue #4764).
OUTCOME_REPLACED = "replaced"


def held_medication_reason_text(hold: Any, lang: str) -> str:
    """The reason of ``hold`` in ``lang`` (English where the language has none).

    A hold the discharge logged (renal function, a bleed, acute kidney injury,
    lactate) states the logged reason; a protocol hold states the holding
    disease's discharge protocol, as the discharge decision does
    (``order_intent.disease_discharge_protocol``)."""
    reason = str(get_attr_or_key(hold, "reason", "") or "")
    if reason in LOGGED_REASON_HOLD_REASONS:
        en = str(get_attr_or_key(hold, "reason_text", "") or "")
        ja = str(get_attr_or_key(hold, "reason_text_ja", "") or "")
        return localized({"en": en, "ja": ja or en}, lang)
    if not reason:
        return t("order_intent.discharge_protocol", lang)
    from clinosim.modules.clinical_course.complication_labels import complication_label

    return t("order_intent.disease_discharge_protocol", lang, disease=complication_label(reason, lang) or reason)


def _day(value: Any) -> str:
    return str(value or "")[:10]


def _build_held_medication_statement(
    hold: Any,
    patient_id: str,
    country: str,
    snapshot_date: str | None = None,
) -> dict | None:
    """The MedicationStatement of one held medication, or ``None`` for a hold
    without a drug or a hold dated after the snapshot."""
    med = get_attr_or_key(hold, "medication", None)
    drug_name = str(get_attr_or_key(med, "drug_name", "") or "")
    hold_date = _day(get_attr_or_key(hold, "hold_date", ""))
    encounter_id = str(get_attr_or_key(hold, "encounter_id", "") or "")
    if not drug_name or not hold_date or not encounter_id:
        return None
    if snapshot_date and hold_date > snapshot_date:
        report(patient_id, hold_date)
        return None
    hold_end_date = _day(get_attr_or_key(hold, "hold_end_date", ""))
    if hold_end_date and snapshot_date and hold_end_date > snapshot_date:
        report(patient_id, hold_end_date)
        hold_end_date = ""  # the drug is not taken again yet as of the snapshot

    lang = lang_for(_country_code(country))
    route = str(get_attr_or_key(med, "route", "") or "")
    concept, _ = _resolve_medication_concept(drug_name, "", country, route=route)
    structural_key = f"{encounter_id}-{drug_key(drug_name)}"
    resource: dict[str, Any] = {
        "resourceType": "MedicationStatement",
        "id": derive_opaque_id(HELD_MEDICATION_ID_PREFIX, structural_key),
        **profile_meta("MedicationStatement", country, "jp_core"),
        "identifier": [wrap_as_identifier(structural_key, HELD_MEDICATION_KEY_SYSTEM)],
        "medicationCodeableConcept": concept,
        "subject": patient_ref(patient_id),
        "context": encounter_ref(encounter_id),
    }
    reason = held_medication_reason_text(hold, lang)
    if hold_end_date and str(get_attr_or_key(hold, "outcome", "") or "") == OUTCOME_REPLACED:
        # Issue #4764: not restarted; another medicine that must not be combined with it is taken instead.
        resource["status"] = STATUS_STOPPED
        resource["effectivePeriod"] = {"start": hold_date, "end": hold_end_date}
        resource["dateAsserted"] = hold_end_date
        if reason:
            resource["statusReason"] = [{"text": reason}]
        resource["note"] = [
            {"text": t("fhir_emit_text.held_medication_replaced_note", lang, hold_date=hold_date, reason=reason)}
        ]
        count("held_medication.statement.stopped")
    elif hold_end_date:
        resource["status"] = STATUS_ACTIVE
        resource["effectivePeriod"] = {"start": hold_end_date}
        resource["dateAsserted"] = hold_end_date
        resource["note"] = [
            {"text": t("fhir_emit_text.held_medication_resumed_note", lang, hold_date=hold_date, reason=reason)}
        ]
        count("held_medication.statement.active")
    else:
        resource["status"] = STATUS_ON_HOLD
        resource["effectivePeriod"] = {"start": hold_date}
        resource["dateAsserted"] = hold_date
        if reason:
            resource["statusReason"] = [{"text": reason}]
        count("held_medication.statement.on_hold")
    dosage = _build_discharge_rx_dosage(med, str(get_attr_or_key(med, "dose", "") or ""), route, drug_name, "", country)
    if dosage:
        resource["dosage"] = [dosage]
    return resource


def _bb_held_medication_statements(ctx: BundleContext) -> list[dict]:
    """The MedicationStatement of each home medication the stay of this record
    held at discharge (Issue #4352). The profile every record of a patient
    shares carries all the patient's holds, so a record states only the holds
    of its own stay (``HeldMedication.encounter_id``)."""
    encounters = ctx.record.get("encounters") or []
    if not encounters:
        return []
    enc_id = str(get_attr_or_key(encounters[0], "encounter_id", "") or "")
    out: list[dict] = []
    for hold in (ctx.patient_data or {}).get("held_medications") or []:
        if str(get_attr_or_key(hold, "encounter_id", "") or "") != enc_id:
            continue
        statement = _build_held_medication_statement(hold, ctx.patient_id, ctx.country, ctx.snapshot_date)
        if statement is not None:
            out.append(statement)
    return out
