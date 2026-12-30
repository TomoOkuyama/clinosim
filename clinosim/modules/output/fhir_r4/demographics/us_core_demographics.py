"""The US Core patient demographic elements that the Patient builder adds for US output.

For each US patient this module decides, from a fixed hash of the patient id and
never from a shared random stream, which of these details the record carries:
individual sex, gender identity, sexual orientation (as its own Observation),
tribal affiliation (American Indian and Alaska Native patients only), whether an
interpreter is needed (and then the preferred language), a middle name and an
email address. The shares come from ``clinosim/locale/us/sogi_demographics.yaml``.
Because no shared random stream is read, the new details cannot move any other
generated value, and a patient always gets the same answers.

Medical terms: SOGI is sexual orientation and gender identity; an interpreter is
needed when the patient speaks English "not well" or "not at all". See
``docs/reference/glossary.md`` for other terms.
"""

from __future__ import annotations

import unicodedata
from typing import Any

from clinosim import determinism
from clinosim.countries import lang_for
from clinosim.locale.loader import load_names, load_us_core_demographics
from clinosim.modules.output.fhir_r4.lib.common import dual_slot_concept, system_coding

_EXT_BASE = "http://hl7.org/fhir/us/core/StructureDefinition/"
_INDIVIDUAL_SEX_URL = _EXT_BASE + "us-core-individual-sex"
_GENDER_IDENTITY_URL = _EXT_BASE + "us-core-genderIdentity"
_INTERPRETER_NEEDED_URL = _EXT_BASE + "us-core-interpreter-needed"
_TRIBAL_AFFILIATION_URL = _EXT_BASE + "us-core-tribal-affiliation"

_SALT = "clinosim:us-core-demographics"


def _salt(label: str, patient: dict) -> str:
    """The hash input of one decision about one patient: a fixed label plus the patient id."""
    return f"{_SALT}:{label}:{patient.get('patient_id', '')}"


def _age(patient: dict) -> int:
    """The patient's age in whole years as stored on the record (0 when absent)."""
    try:
        return int(patient.get("age") or 0)
    except (TypeError, ValueError):
        return 0


def _by_age(bands: list[dict[str, Any]], age: int) -> float:
    """The ``share`` of the first age band whose ``max_age`` is at or above ``age``."""
    for band in bands:
        if age <= int(band["max_age"]):
            return float(band["share"])
    return float(bands[-1]["share"])


def concept_of(entry: dict[str, str], country: str) -> dict[str, Any]:
    """A CodeableConcept for a ``{system, code}`` entry of the data file."""
    return dual_slot_concept(entry["system"], entry["code"], lang_for(country))


def individual_sex_extension(patient: dict, country: str) -> dict[str, Any] | None:
    """The US Core individual-sex extension (the sex used for administrative purposes).

    The record stores one sex, M or F, so that value is stated; any other value
    gives no extension rather than a guessed code.
    """
    entry = (load_us_core_demographics(country).get("individual_sex", {}).get("codes") or {}).get(
        str(patient.get("sex") or "").upper()
    )
    if not entry:
        return None
    return {"url": _INDIVIDUAL_SEX_URL, "valueCoding": system_coding(entry["system"], entry["code"], lang_for(country))}


def gender_identity_answer(patient: dict, country: str) -> str:
    """The gender-identity answer slug on file for the patient, or "" when none is on file.

    Adults only. An answer is on file for the share of patients the data file
    gives; of those some declined, some are transgender (a share scaled by age)
    and the rest identify with the recorded sex. Slugs are the keys of
    ``gender_identity.codes`` in ``sogi_demographics.yaml``.
    """
    cfg = load_us_core_demographics(country)
    gi = cfg["gender_identity"]
    age = _age(patient)
    if age < int(gi["min_age"]):
        return ""
    if not determinism.select_sha_bernoulli(_salt("gi-recorded", patient), float(gi["recorded_share"])):
        return ""
    if determinism.select_sha_bernoulli(_salt("gi-declined", patient), float(gi["declined_share"])):
        return "declined"
    scale = _by_age(cfg["sexual_orientation"]["non_straight_share_by_age"], age) / float(
        gi["overall_non_straight_share"]
    )
    male = str(patient.get("sex") or "").upper() == "M"
    if determinism.select_sha_bernoulli(_salt("gi-transgender", patient), float(gi["transgender_share"]) * scale):
        if determinism.select_sha_bernoulli(
            _salt("gi-nonbinary", patient), float(gi["nonbinary_share_of_transgender"])
        ):
            return "nonbinary"
        return "transgender_to_female" if male else "transgender_to_male"
    return "male" if male else "female"


def gender_identity_extension(patient: dict, country: str) -> dict[str, Any] | None:
    """The US Core gender-identity extension, or None when no answer is on file."""
    answer = gender_identity_answer(patient, country)
    if not answer:
        return None
    entry = load_us_core_demographics(country)["gender_identity"]["codes"][answer]
    return {"url": _GENDER_IDENTITY_URL, "valueCodeableConcept": concept_of(entry, country)}


def interpreter_language(patient: dict, country: str) -> str:
    """The home-language tag of a patient who needs an interpreter, "" for one who does not.

    The chance depends on age (Census ACS: people who speak English "not well"
    or "not at all"); the language is drawn from the language mix of such people.
    """
    lang = load_us_core_demographics(country)["language"]
    share = _by_age(lang["interpreter_needed_share_by_age"], _age(patient))
    if not determinism.select_sha_bernoulli(_salt("interpreter", patient), share):
        return ""
    weights = lang["home_language_weights"]
    return determinism.sha_weighted_choice(
        _salt("home-language", patient), tuple(str(k) for k in weights), tuple(float(v) for v in weights.values())
    )


def interpreter_needed_extension(patient: dict, country: str) -> dict[str, Any]:
    """The US Core interpreter-needed extension: yes when the patient needs an interpreter, else no."""
    codes = load_us_core_demographics(country)["language"]["interpreter_codes"]
    entry = codes["yes" if interpreter_language(patient, country) else "no"]
    return {
        "url": _INTERPRETER_NEEDED_URL,
        "valueCoding": system_coding(entry["system"], entry["code"], lang_for(country)),
    }


def tribal_affiliation_extension(patient: dict, country: str) -> dict[str, Any] | None:
    """The US Core tribal-affiliation extension for an American Indian or Alaska Native patient.

    Only patients of that race get it, and only for the share whose tribe is on
    file; the tribe is drawn from the weighted list in the data file and the
    enrolled flag from its own share.
    """
    cfg = load_us_core_demographics(country)["tribal_affiliation"]
    if str(patient.get("race") or "") != cfg["race_slug"]:
        return None
    if not determinism.select_sha_bernoulli(_salt("tribe-recorded", patient), float(cfg["recorded_share"])):
        return None
    entities = cfg["entities"]
    code = determinism.sha_weighted_choice(
        _salt("tribe", patient), tuple(str(e["code"]) for e in entities), tuple(float(e["weight"]) for e in entities)
    )
    enrolled = determinism.select_sha_bernoulli(_salt("tribe-enrolled", patient), float(cfg["enrolled_share"]))
    return {
        "url": _TRIBAL_AFFILIATION_URL,
        "extension": [
            {
                "url": "tribalAffiliation",
                "valueCodeableConcept": dual_slot_concept("hl7-v3-tribalentityus", code, lang_for(country)),
            },
            {"url": "isEnrolled", "valueBoolean": enrolled},
        ],
    }


def middle_name(patient: dict, country: str) -> str:
    """A middle name for the patient, "" when the person has none on record.

    The share with a middle name comes from the data file; the name is drawn
    from the sex-specific given-name table (weights are birth counts), and is
    never the same as the first name.
    """
    cfg = load_us_core_demographics(country)["middle_name"]
    given = str((patient.get("name") or {}).get("given_name") or "")
    if not given or not determinism.select_sha_bernoulli(_salt("middle-name-has", patient), float(cfg["share"])):
        return ""
    given_key = "given_names_male" if str(patient.get("sex") or "").upper() == "M" else "given_names_female"
    table = load_names(country).get(given_key) or []
    names = tuple(str(e["name"]) for e in table if str(e["name"]) != given)
    if not names:
        return ""
    weights = tuple(float(e["weight"]) for e in table if str(e["name"]) != given)
    return determinism.sha_weighted_choice(_salt("middle-name", patient), names, weights)


def _ascii_slug(text: str) -> str:
    """Lower-case letters and digits only, accents removed ("Zoë O'Neil" gives "zoeoneil")."""
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return "".join(c for c in folded.lower() if c.isalnum())


def email_address(patient: dict, country: str) -> str:
    """A made-up email address for the patient, "" when none is on file.

    The chance depends on age (modelling choice equal to the broadband-subscription
    share of the Census ACS). The address uses a domain reserved for examples
    (RFC 2606), so it cannot reach a real mailbox.
    """
    cfg = load_us_core_demographics(country)["email"]
    age = _age(patient)
    name = patient.get("name") or {}
    given, family = _ascii_slug(str(name.get("given_name") or "")), _ascii_slug(str(name.get("family_name") or ""))
    if age < int(cfg["min_age"]) or not (given and family):
        return ""
    if not determinism.select_sha_bernoulli(_salt("email-on-file", patient), _by_age(cfg["on_file_share_by_age"], age)):
        return ""
    domains = list(cfg["domains"])
    suffix = determinism.sha_index(_salt("email-suffix", patient), 100)
    domain = domains[determinism.sha_index(_salt("email-domain", patient), len(domains))]
    return f"{given}.{family}{suffix:02d}@{domain}"


def sexual_orientation_answer(patient: dict, country: str) -> str:
    """The sexual-orientation answer slug on file for the patient, or "" when none is on file.

    Adults only. An answer is on file for the share of patients the data file
    gives; of those some declined, some are not straight (a share by age band,
    Gallup 2024, divided into bisexual, gay or lesbian, and other) and the rest
    are heterosexual. Slugs are the keys of ``sexual_orientation.codes``.
    """
    so = load_us_core_demographics(country)["sexual_orientation"]
    age = _age(patient)
    if age < int(so["min_age"]):
        return ""
    if not determinism.select_sha_bernoulli(_salt("so-recorded", patient), float(so["recorded_share"])):
        return ""
    if determinism.select_sha_bernoulli(_salt("so-declined", patient), float(so["declined_share"])):
        return "declined"
    if not determinism.select_sha_bernoulli(
        _salt("so-non-straight", patient), _by_age(so["non_straight_share_by_age"], age)
    ):
        return "heterosexual"
    split = so["non_straight_split"]
    return determinism.sha_weighted_choice(
        _salt("so-split", patient), tuple(str(k) for k in split), tuple(float(v) for v in split.values())
    )


def email_telecom(patient: dict, country: str) -> dict[str, str] | None:
    """The email ContactPoint of the patient, or None when no email is on file."""
    address = email_address(patient, country)
    return {"system": "email", "value": address, "use": "home"} if address else None


__all__ = [
    "concept_of",
    "email_telecom",
    "gender_identity_extension",
    "individual_sex_extension",
    "interpreter_language",
    "interpreter_needed_extension",
    "middle_name",
    "sexual_orientation_answer",
    "tribal_affiliation_extension",
]
