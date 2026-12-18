"""Encounter engine: creates an inpatient encounter with a deterministic, cursor-independent id."""

from __future__ import annotations

import hashlib
from datetime import datetime

from clinosim.types.encounter import Encounter, EncounterStatus, EncounterType

_ENCOUNTER_SUFFIX_MODULUS = 10**12  # 12 decimal digits


def _encounter_id_suffix(
    patient_id: str,
    admission_datetime: datetime,
    chief_complaint: str,
    department_id: str,
    visit_number: int,
) -> int:
    """Deterministic 12-digit id suffix, stable regardless of *other* encounters.

    F1: previously a module-global sequential counter assigned
    the suffix, so an encounter's id depended on how many *unrelated*
    encounters (e.g. other patients' readmissions) had already been created
    earlier in the same ``run_beta()`` call. Two cursor runs (differing only
    in ``snapshot_date``) can process a different number of upstream events
    (e.g. one extra readmission becomes eligible on a later cursor), which
    silently shifted every downstream encounter_id by a constant offset —
    breaking cross-cursor byte identity even though the RNG streams feeding
    clinical content are already cursor-stable (see ``derive_phase_rng``).
    Deriving the suffix from a hash of this encounter's own identity instead
    makes it independent of processing order/count, so the identical
    encounter always gets the identical id regardless of cursor or unrelated
    sibling encounters.

    All 5 inputs are folded in (not just patient_id + admission_datetime):
    the outpatient calendar phase schedules a ``chronic_visit`` and a
    ``health_screening`` for the same patient from *independent* per-key
    RNG streams (AD-16), so their randomized visit minute can coincidentally
    collide even though they are different encounters. ``chief_complaint``
    usually differs between such visit kinds, so folding it in (along with
    department_id + visit_number) helps disambiguate — but inputs alone
    cannot rule out a collision, they just reduce its probability. The
    modulus is therefore 12 digits (10**12), not 6: a 6-digit suffix
    (10**6) was confirmed EMPIRICALLY to collide within a single patient at
    p=500 (two different chronic-visit dates hashed to the same suffix,
    silently aliasing two distinct encounters under a `dict[encounter_id]`
    lookup — exactly the kind of AD-31 uniqueness violation this module
    must prevent). 12 digits keeps expected collisions negligible even for
    patients accumulating dozens of encounters across a multi-year
    incremental-snapshot cron history. The id only needs to be unique
    *within one patient* (already namespaced by ``patient_id`` in the
    caller).
    """
    key = f"{patient_id}|{admission_datetime.isoformat()}|{chief_complaint}|{department_id}|{visit_number}"
    digest = hashlib.sha256(key.encode()).digest()[:6]
    return int.from_bytes(digest, "big") % _ENCOUNTER_SUFFIX_MODULUS


def create_inpatient_encounter(
    patient_id: str,
    admission_datetime: datetime,
    chief_complaint: str = "Fever, cough, dyspnea",
    department_id: str = "internal_medicine",
    visit_number: int = 1,
) -> Encounter:
    """Create a new encounter with a deterministic, cursor-independent ID."""
    enc_num = _encounter_id_suffix(patient_id, admission_datetime, chief_complaint, department_id, visit_number)
    enc_id = f"ENC-{patient_id}-{enc_num:012d}"
    return Encounter(
        encounter_id=enc_id,
        patient_id=patient_id,
        episode_id=f"EP-{patient_id}-{enc_num:012d}",
        encounter_type=EncounterType.INPATIENT,
        status=EncounterStatus.IN_PROGRESS,
        department_id=department_id,
        attending_physician_id="",
        admission_datetime=admission_datetime,
        chief_complaint=chief_complaint,
        disease_event_id=f"DE-{patient_id}-001",
    )
