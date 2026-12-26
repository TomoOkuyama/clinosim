"""Derives deterministic random sub-seeds: the same options give the same data, and this module holds
only the derivations that must be reproducible from identifiers alone, such as a stream per module
or phase and key. It makes the generated data reproducible.

Determinism in clinosim means the same options give the same data (see
``docs/design-guides/determinism-and-rng-spec.md``). Randomness is drawn from
the generator in scope (the cohort stream, a person's stream, a stay stream);
this module holds only the derivations that have to be reproducible from
identifiers alone, because the same value is needed in more than one place
or at more than one time:

* :func:`derive_sub_seed` and :func:`derive_phase_rng` -- a stream per
  ``(module or phase, key)``. The forward loop's phases (``PHASE_*``) and the
  roster take their own streams so that a replayed (cached) stay and a
  freshly simulated one start from the same state (``--cache-dir``). ``ENRICHER_SEED_OFFSETS`` gives each post-encounter
  enricher its own offset; offsets must stay unique (guarded by
  ``tests/unit/core/test_seeding.py``).
* Person-coherence seeds -- one value per person that every yearly activation,
  every stay and the longitudinal engine must agree on:
  :func:`baseline_vitals_seed`, :func:`chronic_medication_seed`,
  :func:`chemotherapy_regimen_seed`, :func:`longitudinal_stage_seed`, the
  emergency / guardian contact (and phone) seeds and
  :func:`marital_status_seed`, :func:`identity_person_seed`.
* :func:`enumeration_case_seed` -- the seed of one ``clinosim enumerate`` case.
* :func:`rendezvous_pick` / :func:`id_hashes` / :func:`morse_fall_history_unit`
  -- stable picks from a hash that consume no stream (a membership change must
  move only the keys that pick the changed member).

This module sits below every domain module so any of them can use it without
creating a dependency cycle. The single ``from clinosim import determinism``
import wires ``derive_phase_rng`` into the bit-reproducible RNG proxy -- the
``determinism`` module itself has no ``clinosim.*`` imports, so no cycle.

See AD-16, AD-74.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np

from clinosim import determinism

#: Smallest and largest accepted ``--seed``. The derived sub-seeds below fold a seed into
#: ``[0, 2**32)``, so two seeds that differ by a multiple of ``2**32`` would share their derived streams.
SEED_MIN = 0
SEED_MAX = 2**32 - 1


def validate_seed(value: int) -> int:
    """Return ``value`` if it lies in ``[SEED_MIN, SEED_MAX]``, else raise ``ValueError`` naming the range."""
    if not SEED_MIN <= value <= SEED_MAX:
        raise ValueError(f"seed must be an integer in [{SEED_MIN}, {SEED_MAX}], got {value}")
    return value


def derive_sub_seed(master_seed: int, module_offset: int, key: str) -> int:
    """Stable per-(module, key) sub-seed in ``[0, 2**32)``.

    Uses hashlib (not ``hash()``) so the result is reproducible regardless of
    ``PYTHONHASHSEED``. The formula is fixed: changing it shifts every derived RNG
    stream and therefore all golden output.
    """
    h = int.from_bytes(hashlib.sha256(key.encode()).digest()[:6], "big")
    return (int(master_seed) + module_offset + h) % (2**32)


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
    plus the Day-1 offset within the first cycle window. The seed is kept
    because the same carrier's regimen is re-derived by every yearly calendar
    and must agree across them.

    Sibling of ``chronic_medication_seed`` — same rationale, keyed
    on both patient_id AND cancer_code so a patient carrying multiple
    cancers gets independent regimen draws per site (multi-primary
    survivors are rare but the semantics must be correct when it
    happens).
    """
    salt = "clinosim:chemotherapy-regimen:v1"
    digest = hashlib.sha256(f"{salt}|{patient_id}|{cancer_code}".encode()).digest()[:6]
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
# Convention: new modules MUST use a 16-bit hex ASCII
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
# risk.
ENRICHER_SEED_OFFSETS = {
    "identity": 540_054,  # legacy decimal (grandfathered)
    "microbiology": 770_077,  # legacy decimal (grandfathered)
    "immunization": 0x494D,  # "IM"
    "code_status": 0x4353,  # "CS"
    "family_history": 0x4648,  # "FH"
    "care_level": 0x434C,  # "CL"
    "nursing": 0x4E55,  # "NU"
    "device": 0x4445,  # "DE" — reserved; placement is deterministic (#2208)
    "hai": 0x4841,  # "HA"
    "antibiotic": 0x4142,  # "AB" — reserved; the enricher draws no RNG
    "imaging": 0x4947,  # "IG"
    "allergy": 0x414C,  # "AL"
    "document": 0x444F,  # "DO" — reserved; document stubs draw no RNG
    "triage": 0x5452,  # "TR"
    "health_checkup": 0x4843,  # "HC" (per-patient checkup lab sampling)
    "medication_monitoring": 0x4D4D,  # "MM" (#757 chronic-med → monitoring lab pairs)
    "prophylaxis": 0x5052,  # "PR" (#1071 B6) — reserved; the rule engine draws no RNG
    "resuscitation": 0x5253,  # "RS" (duration of the resuscitation attempt of a full-code death)
    "newborn": 0x4E42,  # "NB" (the newborn workup of a birth record: vitals, Apgar, screens, bilirubin)
    "metabolic": 0x4D45,  # "ME" (the BMI-derived E66 coding, NAFLD and OSA of a person)
}

assert len(set(ENRICHER_SEED_OFFSETS.values())) == len(ENRICHER_SEED_OFFSETS), (
    f"ENRICHER_SEED_OFFSETS contains duplicate values: {ENRICHER_SEED_OFFSETS!r}"
)


# ------------------------------------------------------------------
# Phase-scoped sub-seed offsets (AD-16, AD-74).
#
# run_beta drives one forward month loop (run_forward_loop) that
# interleaves life-event generation, hospital dispatch, readmission,
# the outpatient/healthcare calendar and ED visits through a single
# date-ordered event queue. Each step takes its own phase salt here and
# derives per-key sub-seeds (derive_phase_rng) instead of drawing from one
# shared master RNG, so a stay that is replayed from the cache
# (--cache-dir) and a freshly simulated one start from the same state, and a
# stay's stream does not depend on how many events other steps drew before
# it. This is a structure of the run, not a promise that other patients'
# data stays unchanged when the options change: determinism means the same
# options give the same data (determinism-and-rng-spec §1.1, §3.1).
#
# The roster (PHASE_ROSTER) is the one phase outside the forward loop: it
# is generated once before the population and takes its own stream.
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
PHASE_ROSTER = 0x50524F53  # "PROS"
PHASE_ELECTIVE_BOOKING = 0x50424F4B  # "PBOK"

_PHASE_OFFSETS = {
    "life_event": PHASE_LIFE_EVENT,
    "inpatient_sim": PHASE_INPATIENT_SIM,
    "readmission": PHASE_READMISSION,
    "outpatient_calendar": PHASE_OUTPATIENT_CAL,
    "ed_visit": PHASE_ED_VISIT,
    "death_deferral": PHASE_DEATH_DEFERRAL,
    "roster": PHASE_ROSTER,
    "elective_booking": PHASE_ELECTIVE_BOOKING,
}

assert len(set(_PHASE_OFFSETS.values())) == len(_PHASE_OFFSETS), f"phase offset collision: {_PHASE_OFFSETS!r}"


def derive_phase_rng(master_seed: int, phase_salt: int, key: str) -> np.random.Generator:
    """Return an independent RNG stream per ``(phase, key)`` inside ``run_beta`` (AD-16).

    The same ``(phase, key)`` under the same master seed always receives the
    same stream, so a stay replayed from the cache and a freshly simulated
    one start from the same state (AD-74). The ``key`` argument must be an
    entity identifier that is unique within the phase — for example
    ``event.person_id + timestamp + disease_id``.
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
