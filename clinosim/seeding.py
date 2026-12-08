"""Deterministic sub-seed derivation (AD-16).

Shared helper so every module/enricher derives its own RNG sub-stream from the master
seed the *same* way, without touching the main random stream. Each caller passes a
distinct ``module_offset`` (keep offsets unique across callers — guarded by
``tests/unit/core/test_seeding.py``) and a per-entity ``key`` (patient_id / encounter_id / ...).

This module sits below every domain module so any of them can use it without
creating a dependency cycle. The single ``from clinosim import determinism``
import wires ``derive_phase_rng`` into the bit-reproducible RNG proxy — the
``determinism`` module itself has no ``clinosim.*`` imports, so no cycle.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np

from clinosim import determinism


def derive_sub_seed(master_seed: int, module_offset: int, key: str) -> int:
    """Stable per-(module, key) sub-seed in ``[0, 2**32)``.

    Uses hashlib (not ``hash()``) so the result is reproducible regardless of
    ``PYTHONHASHSEED``. The formula is fixed: changing it shifts every derived RNG
    stream and therefore all golden output.
    """
    h = int.from_bytes(hashlib.sha256(key.encode()).digest()[:6], "big")
    return (int(master_seed) + module_offset + h) % (2**32)


def text_seed(text: str) -> int:
    """Sub-seed in ``[0, 2**32)`` from the full SHA-256 of ``text`` — the
    derivation the newborn, perinatal, aging and person-init streams use
    (``int(hexdigest, 16) % 2**32``). The salted ``text`` names the stream;
    the formula is fixed (changing it shifts those streams)."""
    return int(hashlib.sha256(text.encode()).hexdigest(), 16) % (2**32)


def chronic_medication_seed(patient_id: str) -> int:
    """Per-patient deterministic sub-seed for chronic-medication selection (Issue #439).

    `derive_home_medications` (activator.py) samples a patient's chronic drug
    regimen via `select_with_exclusive_classes` — an `exclusive_classes`
    categorical draw followed by independent Bernoulli picks over the remaining
    drugs. Pre-Issue-439 that sampling drew from the patient-scoped master RNG,
    so YAML edits to `chronic_medications.yaml` (e.g. adding a new drug,
    tweaking a probability, extending an `exclusive_classes` set) silently
    shifted every downstream draw for that patient AND cascaded across the
    whole cohort because the master stream is shared across patients.

    The seed is kept because the same patient's regimen is re-derived by
    every yearly activation and by the longitudinal engine, which must agree.

    Patient IDs are themselves derived deterministically from the master seed
    by population activation, so this sub-seed is stable across runs and
    unique per patient without needing the master seed itself.
    """
    salt = "clinosim:chronic-medication:v1"
    digest = hashlib.sha256(f"{salt}|{patient_id}".encode()).digest()[:6]
    return int.from_bytes(digest, "big") % (2**32)


def issue939_procedure_seed(encounter_id: str, proc_type: str) -> int:
    """Per-(encounter, procedure_type) sub-seed for Issue #939 dispatch draws.

    The five procedure types added for Issue #939 (coronary_pci,
    pacemaker_implant, craniotomy_hematoma_evacuation, ileus_tube_placement,
    bowel_resection) are dispatched from
    ``generate_bedside_procedures`` via a dedicated fork of the rule loop
    that draws from a per-(encounter, proc_type) sub-RNG instead of the
    shared patient-scoped ``rng``. This guarantees the additive
    procedure-emission fix does NOT cascade the master stream — every
    downstream RNG consumer (labs, imaging, discharge Rx, memoize cache)
    keeps its pre-fix byte-shape.

    Keyed on encounter_id (per-admission draws) plus the procedure_type
    discriminator so each of the five dispatch decisions is independent.
    """
    salt = "clinosim:issue939-procedure:v1"
    digest = hashlib.sha256(f"{salt}|{encounter_id}|{proc_type}".encode()).digest()[:6]
    return int.from_bytes(digest, "big") % (2**32)


def procedure_detail_seed(encounter_id: str, proc_type: str) -> int:
    """Per-(encounter, procedure_type) sub-seed for the site details of a
    procedure (Issue #3549): the side of a paired-site operation, the access
    site and target vessel of a PCI, the insertion vein of a central line.

    A separate stream from ``issue939_procedure_seed`` (own salt) and from the
    encounter's shared RNG, so recording a site moves no other draw: every
    downstream consumer (labs, imaging, discharge Rx) keeps its stream
    position and the same procedure keeps the same site across runs.
    """
    salt = "clinosim:procedure-detail:v1"
    digest = hashlib.sha256(f"{salt}|{encounter_id}|{proc_type}".encode()).digest()[:6]
    return int.from_bytes(digest, "big") % (2**32)


def longitudinal_stage_seed(person_id: str, icd_base: str) -> int:
    """Per-(person, code) sub-seed for the first stage of a chronic code that
    joins a person's problem list after the person's yearly snapshots were
    drawn (Issue #4669). The stage is a function of the pair: a simulated stay
    seeds it on the patient and the write-back of a replayed (cached) stay
    seeds it on the person, and both must give the same stage, so neither can
    draw from a stay stream."""
    salt = "clinosim:longitudinal-stage-seed:v1"
    digest = hashlib.sha256(f"{salt}|{person_id}|{icd_base}".encode()).digest()[:6]
    return int.from_bytes(digest, "big") % (2**32)


def chemotherapy_regimen_seed(patient_id: str, cancer_code: str) -> int:
    """Per-(patient, cancer_code) deterministic sub-seed for chemo regimen
    assignment + cycle Day-1 offset (Issue #957 Tier-3-A).

    ``_chemo_cycle_events`` (population/engine.py) samples a chronic-cancer
    carrier's active chemotherapy regimen (Bernoulli against the
    ``by_cancer[code]`` probability distribution in ``chemo_regimens.yaml``)
    plus the Day-1 offset within the first cycle window. Isolating both
    draws from the calendar's shared per-person ``prng`` means adding
    the chemo scheduler does NOT shift any pre-existing calendar event
    (chronic_visit / screening / flu_vax / mammography / …) for either
    cancer patients or non-cancer patients — the entire pre-#957
    calendar stream is byte-identical.

    Sibling of ``chronic_medication_seed`` — same AD-16 rationale, keyed
    on both patient_id AND cancer_code so a patient carrying multiple
    cancers gets independent regimen draws per site (multi-primary
    survivors are rare but the semantics must be correct when it
    happens).
    """
    salt = "clinosim:chemotherapy-regimen:v1"
    digest = hashlib.sha256(f"{salt}|{patient_id}|{cancer_code}".encode()).digest()[:6]
    return int.from_bytes(digest, "big") % (2**32)


def epds_screening_seed(encounter_id: str) -> int:
    """Per-postpartum-visit sub-seed in ``[0, 2**32)`` for the Edinburgh
    Postnatal Depression Scale score (Issue #3751), so recording the screen
    moves no other stream."""
    salt = "clinosim:epds-screening:v1"
    digest = hashlib.sha256(f"{salt}|{encounter_id}".encode()).digest()[:6]
    return int.from_bytes(digest, "big") % (2**32)


def sleep_study_seed(patient_id: str) -> int:
    """Per-patient sub-seed in ``[0, 2**32)`` for the apnea-hypopnea index of the
    baseline polysomnography (Issue #3837), so recording the result moves no
    other stream."""
    salt = "clinosim:sleep-study-ahi:v1"
    digest = hashlib.sha256(f"{salt}|{patient_id}".encode()).digest()[:6]
    return int.from_bytes(digest, "big") % (2**32)


def baseline_vitals_seed(master_seed: int, person_id: str) -> int:
    """Per-person sub-seed in ``[0, 2**32)`` of the baseline vital signs and the
    vital lifts of the person's chronic conditions (Issue #4561). The stream
    depends on the person and the run seed only, so a person's resting heart
    rate, blood pressure and SpO2 do not move between yearly profiles when the
    condition list (and so the draws of the activation stream before it) changes."""
    return _digest_int(f"{master_seed}|baseline_vitals|{person_id}|v1", 4)


# AD-55 Module enricher sub-seed offsets.
#
# Convention (PR1 2026-06-24): new modules MUST use a 16-bit hex ASCII
# offset (2 letters), e.g. 0x4944 = "ID". Identity (540_054) and
# microbiology (770_077) are grandfathered at their legacy decimal values
# to preserve byte-identical output for the 2026-06-24 master. Future
# device + HAI modules will follow the hex-ASCII convention (e.g.,
# device = 0x4456 "DV", hai = 0x4841 "HA").
#
# All values must be unique — duplicates would silently collide two
# modules' RNG streams. The assert below catches accidental clashes at
# import time. See docs/CONTRIBUTING-modules.md for the contributor
# rules and CLAUDE.md "AD-55 enricher patterns" for the architectural
# rule.
#
# NOTE: narrative_pass seeds are caller-supplied (--seed CLI arg →
# TemplateNarrativePass(rng_seed=...)), NOT enricher offsets.
# TemplateNarrativePass is a Stage 2 post-simulation pass, not a
# POST_ENCOUNTER / POST_RECORDS enricher. β-JP-1 LLMNarrativePass will
# derive its own sub-seed here if it needs one (LLM randomness lives
# server-side; the pass RNG is only for local sampling like fact-order
# permutation, currently unused). Adding an aspirational scaffold
# offset that no code path calls is a PR-90 class "green tripwire"
# risk (see PR #131 adv-1 F-5 for the removal rationale).
ENRICHER_SEED_OFFSETS = {
    "identity": 540_054,  # legacy decimal (grandfathered)
    "microbiology": 770_077,  # legacy decimal (grandfathered)
    "immunization": 0x494D,  # "IM"
    "code_status": 0x4353,  # "CS"
    "family_history": 0x4648,  # "FH"
    "care_level": 0x434C,  # "CL"
    "nursing": 0x4E55,  # "NU"
    "device": 0x4445,  # "DE" (PR-A) — reserved; placement is deterministic (#2208)
    "hai": 0x4841,  # "HA" (PR-B)
    "antibiotic": 0x4142,  # "AB" (PR3b-1) — reserved; the enricher draws no RNG
    "imaging": 0x4947,  # "IG" (Tier 1 #2 PR1, imaging chain)
    "allergy": 0x414C,  # "AL" (Tier 1 #3 α-min-1 PR1, allergy module)
    "document": 0x444F,  # "DO" (Tier 1 #3 α-min-1 PR1) — reserved; document stubs draw no RNG
    "triage": 0x5452,  # "TR" (Tier 1 #3 α-min-2 PR1, triage module)
    "health_checkup": 0x4843,  # "HC" (per-patient checkup lab sampling)
    "medication_monitoring": 0x4D4D,  # "MM" (#757 chronic-med → monitoring lab pairs)
    "prophylaxis": 0x5052,  # "PR" (#1071 B6) — reserved; the rule engine draws no RNG
}

assert len(set(ENRICHER_SEED_OFFSETS.values())) == len(ENRICHER_SEED_OFFSETS), (
    f"ENRICHER_SEED_OFFSETS contains duplicate values: {ENRICHER_SEED_OFFSETS!r}"
)


# ------------------------------------------------------------------
# Phase-scoped sub-seed offsets (F1 cross-cursor determinism).
#
# run_beta drives one forward month loop (run_forward_loop) that
# interleaves life-event generation, hospital dispatch, readmission,
# the outpatient/healthcare calendar and ED visits through a single
# date-ordered event queue. If these steps drew from one shared master
# RNG, a cursor advance (snapshot_date change) that changes the event
# count in one step would shift the RNG state seen by every later
# draw — so the same patient X would end up with a different result
# under the new cursor, and "the shared interval between the output at
# cursor A and the output at cursor B is bytewise identical" would not
# be guaranteed.
#
# Each step therefore takes its own phase salt here and derives per-key
# sub-seeds (derive_phase_rng), bypassing the master RNG entirely, so a
# cursor advance or a change in dispatch order does not propagate
# across steps.
#
# Convention: 32-bit values whose four bytes are ASCII uppercase
# letters, using the 0x504xxxxx range to avoid collisions with the
# existing ENRICHER_SEED_OFFSETS values.
PHASE_LIFE_EVENT = 0x504C4556  # "PLEV"
PHASE_INPATIENT_SIM = 0x50494E50  # "PINP"
PHASE_READMISSION = 0x50524541  # "PREA"
PHASE_OUTPATIENT_CAL = 0x504F5054  # "POPT"
PHASE_ED_VISIT = 0x50454456  # "PEDV"
PHASE_DEATH_DEFERRAL = 0x50444546  # "PDEF"

_PHASE_OFFSETS = {
    "life_event": PHASE_LIFE_EVENT,
    "inpatient_sim": PHASE_INPATIENT_SIM,
    "readmission": PHASE_READMISSION,
    "outpatient_calendar": PHASE_OUTPATIENT_CAL,
    "ed_visit": PHASE_ED_VISIT,
    "death_deferral": PHASE_DEATH_DEFERRAL,
}

assert len(set(_PHASE_OFFSETS.values())) == len(_PHASE_OFFSETS), f"phase offset collision: {_PHASE_OFFSETS!r}"


def derive_phase_rng(master_seed: int, phase_salt: int, key: str) -> np.random.Generator:
    """Return an independent RNG stream per ``(phase, key)`` inside ``run_beta`` (AD-16).

    Cursor A and cursor B asking for the same ``(phase, key)`` receive
    the same stream, which guarantees cross-cursor byte-identity. The
    ``key`` argument must be an entity identifier that is unique within
    the phase — for example ``event.person_id + timestamp +
    disease_id``.
    """

    return determinism.default_rng(derive_sub_seed(master_seed, phase_salt, key))


def _hash64(text: str) -> int:
    return int.from_bytes(hashlib.sha256(text.encode()).digest()[:8], "big")


def id_hashes(ids: Sequence[str]) -> np.ndarray:
    """64-bit hashes of ``ids`` for :func:`rendezvous_pick` (compute once per pool)."""
    import numpy as np

    return np.fromiter((_hash64(i) for i in ids), dtype=np.uint64, count=len(ids))


def rendezvous_pick(key: str, ids: Sequence[str], hashes: np.ndarray | None = None) -> int:
    """Index of the member of ``ids`` that ``key`` picks, uniformly and stably.

    Rendezvous (highest-random-weight) hashing: each member's hash is mixed
    with the key's hash (splitmix64 finaliser) and the smallest score wins.
    The pick does not depend on the order of ``ids``, and adding or removing
    a member changes only the keys that pick that member — unlike indexing a
    list with a random integer, where one membership change shifts every
    later pick (Issue #2357). No RNG stream is consumed. ``hashes`` is
    ``id_hashes(ids)``, passed when the same pool serves many keys.
    """
    import numpy as np

    h = id_hashes(ids) if hashes is None else hashes
    z = h ^ np.uint64(_hash64(key))
    z = (z ^ (z >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
    z = (z ^ (z >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
    z = z ^ (z >> np.uint64(31))
    return int(np.argmin(z))


def morse_fall_history_unit(patient_id: str, encounter_id: str) -> float:
    """A stable uniform [0, 1) per (patient, stay) for the Morse "history of
    falling" item (Issue #2692): drawn from a hash, so it consumes no RNG
    stream and is the same on every day of the stay."""
    salt = "clinosim:morse-fall-history:v1"
    digest = hashlib.sha256(f"{salt}|{patient_id}|{encounter_id}".encode()).digest()[:6]
    return int.from_bytes(digest, "big") / float(2**48)


# ---------------------------------------------------------------------------
# Named per-entity seeds moved here from their call sites (Issue #2839).
# Each keeps its original salt, digest slice and modulus, so the streams
# they seed are unchanged.
# ---------------------------------------------------------------------------


def _digest_int(text: str, n_bytes: int) -> int:
    return int.from_bytes(hashlib.sha256(text.encode()).digest()[:n_bytes], "big")


def complication_antibiotic_seed(encounter_id: str, day: int, complication: str) -> int:
    """Per-(encounter, hospital day, complication) seed of the staff draw of the
    medication administrations of an antibiotic started for a complication
    (Issue #3543, 64-bit); the stay's own RNG is not read."""
    return _digest_int(f"complication-antibiotic:{encounter_id}:{day}:{complication}", 8)


def complication_treatment_seed(encounter_id: str, day: int, complication: str, action: str) -> int:
    """Per-(encounter, hospital day, complication, action) seed of the staff draw
    of the medication administrations of an anticoagulant or IV PPI started
    for a complication (Issue #3864, 64-bit); the stay's own RNG is not read."""
    return _digest_int(f"complication-treatment:{encounter_id}:{day}:{complication}:{action}", 8)


def co_disease_orders_seed(encounter_id: str) -> int:
    """Per-encounter seed of the admission orders of a mixed admission's
    co-disease (Issue #3392, 64-bit): the placement times of its labs,
    medications and studies. The stay's own RNG is not read, so the primary
    disease's orders and the rest of the stay do not move."""
    return _digest_int(f"co-disease-orders:{encounter_id}", 8)


def terminal_course_seed(patient_id: str, encounter_id: str) -> int:
    """Per-stay seed of the measurement noise of the vitals charted in the
    final hours before an in-hospital death (Issue #2985, 64-bit)."""
    return _digest_int(f"terminal:{patient_id}:{encounter_id}", 8)


def resuscitation_seed(patient_id: str, encounter_id: str) -> int:
    """Per-stay seed of the duration of the resuscitation attempt that ends a
    full-code in-hospital death (Issue #3483, 64-bit)."""
    return _digest_int(f"resuscitation:{patient_id}:{encounter_id}", 8)


def airway_declined_seed(encounter_id: str) -> int:
    """Per-stay seed of the decision to decline intubation (Issue #3551, 64-bit); the
    stay's own RNG is not read."""
    return _digest_int(f"airway-declined:{encounter_id}", 8)


def newborn_seed(key: str) -> int:
    """Per-mother (or per-key) seed for newborn attributes, bed and delivery
    mode draws, in ``[0, 2**32)``."""
    return _digest_int(f"clinosim:newborn:v1|{key}", 6) % (2**32)


def newborn_conditions_seed(mother_id: str) -> int:
    """Per-mother seed of the newborn condition roll (jaundice, preterm,
    dermatitis, RDS), in ``[0, 2**32)``; separate from :func:`newborn_seed`."""
    return _digest_int(f"clinosim:newborn-conditions:v1|{mother_id}", 6) % (2**32)


def emergency_contact_seed(person_id: str, date_of_birth: str) -> int:
    """Per-person seed of the adult emergency-contact draw (relationship,
    contact sex, given name), in ``[0, 2**32)`` (Issue #3186). Keyed on the
    birth date as well as the id so one id names different contacts under
    different master seeds; a stream of the person's own, so every yearly
    activation of the person draws the same contact."""
    return _digest_int(f"clinosim:emergency-contact:v1|{person_id}|{date_of_birth}", 6) % (2**32)


def emergency_contact_phone_seed(person_id: str, date_of_birth: str) -> int:
    """Per-person seed of an adult emergency contact's own phone number, in
    ``[0, 2**32)`` (Issue #3695). Keyed like :func:`emergency_contact_seed`
    with its own salt, so the number is stable across a person's records."""
    return _digest_int(f"clinosim:emergency-contact-phone:v1|{person_id}|{date_of_birth}", 6) % (2**32)


def guardian_contact_seed(person_id: str, date_of_birth: str) -> int:
    """Per-person seed of a minor's parent-contact draw (relationship, contact
    sex, given name), in ``[0, 2**32)`` (Issue #3658). Separate from the adult
    :func:`emergency_contact_seed`."""
    return _digest_int(f"clinosim:guardian-contact:v1|{person_id}|{date_of_birth}", 6) % (2**32)


def guardian_contact_phone_seed(person_id: str, date_of_birth: str) -> int:
    """Per-person seed of a minor's parent-contact phone number, in
    ``[0, 2**32)`` (Issue #3832). Own salt, so the number is stable across a
    person's records."""
    return _digest_int(f"clinosim:guardian-contact-phone:v1|{person_id}|{date_of_birth}", 6) % (2**32)


def marital_status_seed(person_id: str, date_of_birth: str) -> int:
    """Per-person seed of the marital-status draw, in ``[0, 2**32)`` (Issue
    #3189). Keyed like :func:`emergency_contact_seed`; a stream of the person's
    own, so every record of the person carries one status."""
    return _digest_int(f"clinosim:marital-status:v1|{person_id}|{date_of_birth}", 6) % (2**32)


def enumeration_case_seed(base_seed: int, case_key: str) -> int:
    """Seed of one ``clinosim enumerate`` case, in ``[0, 2**32)``."""
    return _digest_int(f"enumerate:{base_seed}:{case_key}", 4)


def identity_person_seed(master_seed: int, person_id: str) -> int:
    """Seed of a person's identity / insurance assignment draw."""
    return (
        _digest_int(f"{master_seed}|identity_person|{person_id}|v1", 4)
        + master_seed
        + ENRICHER_SEED_OFFSETS["identity"]
    )
