"""Layer-1 population record types (catchment generation).

Plain runtime data types (AD-18 @dataclass) shared between the population module and
the simulator. The behaviour-bearing containers (Household, PopulationRegistry) stay in
the population module; only the data records that cross module boundaries live here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from clinosim.types.identity import IdentityTimeline
from clinosim.types.patient import (
    DischargeState,
    HeldMedication,
    HomeMedication,
    OutpatientVisitLedger,
    TemporalStatePeriod,
)

if TYPE_CHECKING:
    from clinosim.types.longitudinal import YearSnapshot

if TYPE_CHECKING:
    from clinosim.types.allergy import Allergy

__all__ = ["HospitalizationSummary", "PersonRecord", "LifeEvent", "TemporalStatePeriod"]

_DEATH_PLACES = frozenset({"hospital", "community"})


@dataclass
class HospitalizationSummary:
    """Compact record of a past hospitalization, persisted in Layer 1."""

    encounter_id: str
    disease_id: str
    admission_date: date
    discharge_date: date
    los_days: int
    outcome: str  # "discharged" | "deceased" | "transferred"
    discharge_diagnoses: list[str] = field(default_factory=list)  # ICD codes
    discharge_medications: list[str] = field(default_factory=list)  # drug names
    # Issue #4544: the acute offsets at a live discharge (None for a death or
    # a stay without a chronic baseline state); later encounters read it
    # through ``PersonRecord.visit_ledger.discharge_states``.
    discharge_state: DischargeState | None = None
    was_readmission: bool = False
    # Issue #4641: the stay included a transfer to the ICU (read by the archetype-modifier names
    # ``prior_icu_admission`` / ``prior_icu_for_asthma`` of a later admission).
    icu_transferred: bool = False


@dataclass
class PersonRecord:
    """Layer 1 person record — lightweight but retains medical history."""

    person_id: str
    household_id: str
    age: int
    sex: str
    date_of_birth: date
    family_name: str = ""
    given_name: str = ""
    phonetic: str | None = None
    blood_type: str = "A"  # "A" | "B" | "O" | "AB"
    rh_factor: str = "+"  # "+" | "-" (RhD status)
    # Address and contact (shared at household level)
    postal_code: str = ""
    state: str = ""
    city: str = ""
    address_line: str = ""
    phone_home: str = ""
    phone_mobile: str = ""
    # Guardian of a child born in the simulation (the mother), kept on the
    # long-lived record so every later activation of the child carries the
    # same emergency contact (Issue #2880).
    guardian_contact_name: str = ""
    guardian_contact_phone: str = ""
    guardian_contact_relationship: str = ""
    guardian_contact_sex: str = ""
    guardian_contact_role: str = ""
    guardian_contact_family_name: str = ""
    guardian_contact_given_name: str = ""
    # Issue #3186: the adult emergency contact, chosen at the person's first
    # adult activation and reused by every later one, so all records of the
    # person name the same contact. The phone is not kept: it is the
    # household phone at each activation.
    emergency_contact_name: str = ""
    emergency_contact_relationship: str = ""
    # Issue #3599: the contact's sex, specific v3-RoleCode and name parts.
    emergency_contact_sex: str = ""
    emergency_contact_role: str = ""
    emergency_contact_family_name: str = ""
    emergency_contact_given_name: str = ""
    # Issue #3189: the marital status (HL7 v3-MaritalStatus code), drawn at
    # the first adult activation from the locale's census table and kept, so
    # every record of the person carries it; the emergency contact above is
    # drawn conditional on it.
    marital_status: str = ""
    chronic_conditions: list[str] = field(default_factory=list)
    # Issue #4644: on maintenance dialysis (a CKD stage G5 person selected by the
    # country's sourced share, ``patient.dialysis_marker``); sticky once set.
    maintenance_dialysis: bool = False
    # Issue #2867: when each chronic code is first on the problem list.
    # ``chronic_tracked_from`` is the first simulated year the yearly aging
    # pass saw this person (``None`` outside a simulation run);
    # ``chronic_first_year[code]`` is the first simulated year the code was
    # on ``chronic_conditions`` (at a year boundary or at the person's first
    # activation in that year). A code first seen after
    # ``chronic_tracked_from`` is incident during the run; the activator
    # dates its onset before that year so no visit precedes it.
    chronic_tracked_from: int | None = None
    chronic_first_year: dict[str, int] = field(default_factory=dict)
    # Issue #3037: the onset date of each chronic code, fixed the first time a
    # record dates it (a newborn's at birth, otherwise the first activation).
    # The profile is re-activated every simulated year; each activation
    # reuses this date, so every record of the person shows one onset.
    chronic_onset: dict[str, date] = field(default_factory=dict)
    current_medications: list[HomeMedication] = field(default_factory=list)  # active medications (see #452)
    # Issue #4243: the home medications a disease protocol held at a discharge,
    # kept off ``current_medications`` until the drug is a current medication
    # again (``HeldMedication.hold_end_date``); copied to every activated profile.
    held_medications: list[HeldMedication] = field(default_factory=list)
    # Issue #4764: the person id of the mother of a child born during the run;
    # "" for everyone of the initial population.
    mother_person_id: str = ""
    # Occupation category (drives work-related injury risk); see PatientProfile.occupation
    occupation: str = "other"
    # Lifestyle attributes (set at generation time; drive disease risk multipliers)
    bmi: float = 22.0
    smoking_status: str = "never"  # "never" | "former" | "current"
    alcohol_use: str = "none"  # "none" | "social" | "heavy"
    # Issue #2166: the person's single death record. Written only through
    # ``record_death`` — by the inpatient dispatcher for in-hospital deaths
    # ("hospital") and by the annual community-mortality draw
    # (``population/mortality.py``) for deaths outside this hospital's
    # inpatient stays ("community"). ``is_alive`` and
    # ``is_alive_at(t)`` are derived from it. Stays ``None`` for persons
    # who survive the window.
    date_of_death: date | None = None
    death_place: str | None = None  # "hospital" | "community"
    # Issue #2984: the time of death when it is documented — the expired
    # encounter's discharge for an in-hospital death. ``None`` for a death
    # known by date alone (a community death).
    death_datetime: datetime | None = None
    # Issue #2168: first day the person takes part in the simulated
    # population (life events, calendar, ED). ``None`` for the initial
    # cohort, who are part of it from the start; for a newborn, the day
    # after the birth-stay discharge, since care during the birth stay
    # belongs to the birth encounter.
    enrollment_start: date | None = None
    care_seeking_threshold: float = 0.3
    has_visited_hospital: bool = False
    visit_count: int = 0
    last_discharge_date: date | None = None
    last_encounter_id: str | None = None
    last_disease_id: str | None = None
    hospitalization_history: list[HospitalizationSummary] = field(default_factory=list)
    # Resident identifier & insurance enrollment (AD-54); populated by a separate
    # post-generation pass (clinosim.modules.identity.assign_identities).
    identity: IdentityTimeline | None = None
    # Allergy history; populated by allergy enricher
    # (POST_POPULATION). activator.py reads this instead of generating its own.
    # None = enricher hasn't run; [] = enricher ran, patient has no allergy.
    # will make the enricher the sole source and remove the activator block.
    allergies: list[Allergy] | None = None
    # Atopic-march inheritance multiplier (Issue #1581 Phase C.2). Scales
    # the annual Bernoulli rate for new-allergy emergence in
    # ``aging._allergy_drift``. The initial-cohort generator leaves this
    # at 1.0 (no bump); ``register_newborn`` reads the mother's allergy
    # list at registration and raises the multiplier when the mother is
    # atopic, so children of allergic mothers have a higher per-year
    # chance of developing their own allergy. 1.0 is clinically neutral,
    # 2.0 is the single-atopic-parent rough OR from standard allergy
    # epidemiology (Bousquet et al 2008 Allergy; Hong et al 2012
    # Pediatr Allergy Immunol). Deliberately capped since we currently
    # only observe the mother — a two-parent model would push toward
    # ~3-4x per the same literature (Phase C.2 follow-up).
    atopic_predisposition: float = 1.0
    # Phase 1 longitudinal state-evolution subsystem (Issue #1695,
    # ``docs/superpowers/specs/2026-10-20-longitudinal-state-evolution-design.md``).
    # One entry per sim year per alive person, populated by
    # ``clinosim.modules.longitudinal.engine.initial_snapshot`` at
    # Layer-1 generation and ``advance_one_year`` from the aging
    # driver. Replaces ``glycemic_trajectory`` as the single source
    # of truth for continuous latents (HbA1c, LDL in later phases) and
    # discrete stages (CKD, CCS, NYHA, CDR in later phases). Empty
    # list for pre-engine fixtures.
    longitudinal_history: list[YearSnapshot] = field(default_factory=list)
    # Issue #1581 Phase C.3 — single-gene disease carrier status.
    # Keyed by ICD code, valued with one of:
    #   "normal"   — no disease allele
    #   "carrier"  — heterozygous (asymptomatic for recessive conditions)
    #   "affected" — homozygous (autosomal) or hemizygous male
    #                (X-linked), symptomatic
    # Populated at initial-cohort generation via race-conditional SHA
    # sampling, and at ``register_newborn`` time via Mendelian Punnett
    # from parent phenotypes. Affected persons also carry the ICD
    # code on ``chronic_conditions`` so the condition emits through
    # the standard FHIR disease pipeline. Empty for codes outside the
    # catalog.
    carrier_status: dict[str, str] = field(default_factory=dict)
    # Issue #1581 — race / ethnicity (US only). Previously resampled on
    # every ``activate_patient`` call, which meant the same person could
    # see a different race across encounters within a sim. Now stored
    # once on the PersonRecord so activation reads a stable value, and
    # the newborn's ``register_newborn`` can inherit the mother's race
    # / ethnicity (family-level attribute). Empty string means
    # "unassigned" — the locale has no race_distribution yaml
    # (JP) or the person pre-dates this field (test fixtures). The
    # activator falls back to its original per-call sampling in that
    # case so backwards compatibility is preserved.
    race: str = ""
    ethnicity: str = ""
    # Time-boxed lifecycle states (META #957 Incr 1). Populated over the
    # life of the simulation by state-scoped generators (currently only
    # the pregnancy-lifecycle generator; cancer active-treatment / acute
    # medication courses / remission arrive in later increments). Distinct
    # from ``chronic_conditions`` which stays for truly chronic diseases
    # (HTN, DM, CKD) that do not have a lifecycle.
    state_periods: list[TemporalStatePeriod] = field(default_factory=list)
    # Outpatient bookkeeping shared by every per-year PatientProfile of this
    # person (Issue #2862): the patient cache holds one profile per
    # (person, year), so a ledger kept only on the profile restarted each
    # year and a ``baseline_only`` procedure fired once per year.
    visit_ledger: OutpatientVisitLedger = field(default_factory=OutpatientVisitLedger, compare=False, repr=False)

    def __post_init__(self) -> None:
        """Issue #452 PR 1 migration shim: accept legacy `list[str]` fixtures
        for `current_medications`. Same behavior as
        `PatientProfile.__post_init__`."""
        from clinosim.types.patient import _normalize_home_medications

        self.current_medications = _normalize_home_medications(self.current_medications)

    def get_active_state(self, state_type: str, at_date: date | None = None) -> TemporalStatePeriod | None:
        """Return the (single) active period of ``state_type`` on ``at_date``,
        or ``None`` if the person has no such active period.

        When ``at_date is None``, "active" means "still open" (``end_date``
        is None) — this is the natural query for the pregnancy generator
        checking "is she pregnant right now, unresolved".

        Assumes at most one active period per state_type at a time — this
        holds for pregnancy by biology (no overlapping pregnancies) and is
        expected to hold for the other lifecycle states as they arrive.
        """
        for period in self.state_periods:
            if period.state_type != state_type:
                continue
            if at_date is None:
                if period.end_date is None:
                    return period
            else:
                if period.is_active_at(at_date):
                    return period
        return None

    def has_active_state(self, state_type: str, at_date: date | None = None) -> bool:
        """Convenience wrapper around ``get_active_state``."""
        return self.get_active_state(state_type, at_date) is not None

    @property
    def is_alive(self) -> bool:
        """True when no death has been recorded for the person.

        This is the window-end view. Event gates that run at a point in
        time use :meth:`is_alive_at` instead, because a recorded death can
        still lie after the event being gated.
        """
        return self.date_of_death is None

    def record_death(self, when: date, place: str, at: datetime | None = None) -> None:
        """Record the person's death (Issue #2166).

        The earliest recorded death wins. A pre-sampled community death
        later in the window is replaced by an earlier in-hospital death,
        and a later death is ignored. ``at`` is the documented time of
        death when there is one (Issue #2984); it is stored with the
        winning death, so a death known by date alone clears it.
        """
        if place not in _DEATH_PLACES:
            raise ValueError(f"death place must be one of {sorted(_DEATH_PLACES)}, got {place!r}")
        if self.date_of_death is None or when < self.date_of_death:
            self.date_of_death = when
            self.death_place = place
            self.death_datetime = at

    def is_in_population_at(self, when: date) -> bool:
        """True when the person is alive and enrolled on ``when`` (Issue #2168).

        This is the gate for population events. ``is_alive_at`` answers the
        biological question; a newborn is alive during the birth stay but is
        not yet eligible for population events.
        """
        if self.enrollment_start is not None and when < self.enrollment_start:
            return False
        return self.is_alive_at(when)

    def is_in_population_during(self, start: date, end: date) -> bool:
        """True when the person is in the population on any day of ``[start, end]``."""
        first = max(start, self.enrollment_start or self.date_of_birth, self.date_of_birth)
        return first <= end and self.is_alive_at(first)

    def keep_chronic_onsets(self, conditions: Any) -> None:
        """Fix the onset of each dated condition not yet dated (Issue #3037).
        Draws nothing."""
        for cond in conditions or ():
            code, onset = getattr(cond, "code", ""), getattr(cond, "onset_date", None)
            if code and onset is not None:
                self.chronic_onset.setdefault(code, onset)

    def note_chronic_conditions(self, year: int) -> None:
        """Record ``year`` as the first simulated year of every chronic code
        not yet recorded (Issue #2867). Draws nothing."""
        for code in self.chronic_conditions:
            self.chronic_first_year.setdefault(code, year)

    def is_alive_at(self, when: date) -> bool:
        """Return True if the person is alive at ``when`` (Issue #1114 C11g-2).

        Rule: alive iff ``date_of_birth <= when`` (the person has already
        been born) AND (``date_of_death is None`` OR ``when < date_of_death``).
        The death day itself counts as not-alive — matches the standard
        actuarial convention that a person "dies on" their death date and
        is unavailable for events scheduled on that day or later. The
        pre-birth guard (Issue #1564 Phase 1 follow-up) protects newborns
        registered mid-sim from receiving events dated before their
        delivery (healthcare calendar iterates every cal_year including
        years before a newborn's birth; without this guard a pediatric
        well-child visit scheduled at month=3 of a baby's birth year
        would fire for a date the baby did not yet exist).
        """
        if self.date_of_birth is not None and when < self.date_of_birth:
            return False
        if self.date_of_death is None:
            return True
        return when < self.date_of_death

    def state_history(self, state_type: str) -> list[TemporalStatePeriod]:
        """Return every period of ``state_type`` (open + closed), in
        insertion order — which for a period-per-episode generator is
        chronological."""
        return [p for p in self.state_periods if p.state_type == state_type]


@dataclass(frozen=True)
class LifeEvent:
    """A scheduled event in a person's life (an acute disease onset, a chronic visit, a screening, an ED visit and
    so on) with its date.

    A value: it cannot be changed, so two queued events can hold the same one."""

    person_id: str
    event_type: str  # "acute_disease_onset" | "chronic_exacerbation" | "trauma" |
    #                   "unknown_condition" | "chronic_visit" | "health_screening" |
    #                   "ed_visit" | "followup"
    event_date: date
    severity: float = 0.5  # 0.0-1.0
    condition_type: str = "known_disease"  # "known_disease" | "mixed" | "unknown" |
    #                                        "chronic_followup" | "screening" | "ed_visit"
    disease_id: str = ""
    encounter_type: str = "inpatient"  # "inpatient" | "outpatient" | "emergency"
    requires_hospital: bool = False
    is_readmission: bool = False
    prior_encounter_id: str | None = None
    readmission_number: int = 0
    protocol_source: str = ""  # YAML file that defines this encounter's protocol
    # ``chemo_visit`` (Issue #3568): the 1-based cycle of the regimen's course
    # that the visit gives (0 = not a chemotherapy cycle visit).
    chemo_cycle: int = 0
    # ``chemo_visit`` (Issue #4620): the 1-based day of the cycle the visit
    # gives. A regimen whose label gives drugs on a second day (FOLFOX) has a
    # visit on Day 2 of each cycle; every other event is a Day-1 visit.
    chemo_day: int = 1
    # ``chemo_visit`` (Issue #4689): how many times the visit is a re-check of a Day-1 dose
    # that was delayed for a low blood count (0 = a visit of the cycle's calendar).
    chemo_recheck: int = 0
