"""Procedure / rehabilitation CIF record types.

Plain runtime data types (AD-18 @dataclass). Per AD-30 the CIF is language-neutral —
procedure display names are NOT stored; consumers resolve them via
``code_lookup("k-codes"|"cpt", code, lang)``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

# See clinosim/types/clinical.py for rationale (determinism chain, 2026-07-04).
_UNSET_DATETIME = datetime(1970, 1, 1)

__all__ = ["ProcedureRecord", "RehabSession"]


@dataclass
class ProcedureRecord:
    """Complete record of a surgical/procedural event."""

    procedure_id: str = ""
    patient_id: str = ""
    encounter_id: str = ""
    procedure_type: str = ""  # "orif" | "hemiarthroplasty" | "thoracentesis" | ...
    procedure_code: str = ""  # K-code (JP) or CPT (US) — primary code for this country
    procedure_code_jp: str = ""  # K-code (always populated if available)
    procedure_code_us: str = ""  # CPT (always populated if available)
    # Explicit coding-system key for the primary ``procedure_code`` when it
    # is NOT the country default (K-codes on JP / CPT on US). Example:
    # SNOMED-authored neonatal screens (newborn hearing screen 413083006;
    # newborn metabolic screen 428447008) set ``procedure_system_key=
    # "snomed-ct"`` so the FHIR emit path stamps ``coding[0].system`` with
    # the SNOMED CT URI instead of the CPT URI (M2, cycle-2). Empty string
    # falls back to the country default + the Phase 4d.2 CPT-swap. Any
    # key resolvable via ``clinosim.codes.get_system_uri`` is accepted.
    procedure_system_key: str = ""
    # Issue #3868: the internal chronic-condition code the procedure is done
    # for (a cancer's surveillance colonoscopy: the cancer), when it is not the
    # diagnosis of the encounter it sits on. Empty: the encounter's own
    # diagnosis is the reason.
    indication_code: str = ""
    # Per AD-30 (CIF is language-neutral), procedure display name is NOT stored
    # in CIF. Consumers resolve via code_lookup("k-codes"|"cpt", code, lang).

    # Timing
    start_datetime: datetime = field(default_factory=lambda: _UNSET_DATETIME)
    end_datetime: datetime = field(default_factory=lambda: _UNSET_DATETIME)
    duration_minutes: int = 90

    # Team
    primary_surgeon_id: str = ""
    anesthesiologist_id: str = ""
    assistant_ids: list[str] = field(default_factory=list)

    # Anesthesia. Empty / None means not recorded (Issue #3257): each
    # constructor sets the anesthesia of its procedure (procedure catalog or
    # the generator's YAML); only the surgical path assesses an ASA class.
    anesthesia_type: str = ""  # "general" | "spinal" | "regional" | "local" | "sedation" | "none"
    asa_class: int | None = None

    # Findings
    estimated_blood_loss_ml: int | None = None  # set only where the blood loss is modelled
    # Tissue sent to histopathology, as ``specimen_type`` keys of
    # codes/data/snomed-maps.yaml (``appendix``, ``gallbladder``; Issue #3284).
    specimens_sent: list[str] = field(default_factory=list)
    implants_used: list[str] = field(default_factory=list)
    intraop_complications: list[str] = field(default_factory=list)

    # Pre/post
    preop_diagnosis: str = ""
    postop_diagnosis: str = ""

    # Surgical approach (from disease YAML procedure.approach)
    approach: str = ""

    # FHIR Procedure structural fields (SNOMED CT codes)
    # category_code: 387713003 surgical / 103693007 diagnostic / 277132007 therapeutic
    category_code: str = ""
    body_site_code: str = ""  # SNOMED body site (empty if not applicable)
    # Site details (Issue #3549); empty = not applicable / not recorded.
    # ``laterality`` of a paired-site operation ("left" | "right"); for a PCI the
    # SNOMED CT concepts of the arterial ``access_site`` and the treated
    # ``target_vessel``. A central line's insertion vein is ``body_site_code``.
    laterality: str = ""
    access_site: str = ""
    target_vessel: str = ""
    # outcome_code: 385669000 successful / 385670004 partial / 385671000 unsuccessful
    outcome_code: str = ""
    # True while the outcome is not known at the snapshot (a newborn metabolic screen whose
    # result is reported later, Issue #4387): the FHIR Procedure states no outcome, not even
    # the default "Successful". Written to the CIF only when set (``cif_record_dict``).
    outcome_pending: bool = False
    complication_codes: list[str] = field(default_factory=list)  # SNOMED complication codes
    location_id: str = ""  # FHIR Location id (e.g. "loc-or-1" for operating rooms)

    def sync_duration(self) -> None:
        """State ``duration_minutes`` as the length of the period
        (``end_datetime - start_datetime``, whole minutes). Every writer that
        sets or moves an end calls it, so the two never disagree (Issue #4438)."""
        self.duration_minutes = int((self.end_datetime - self.start_datetime).total_seconds() // 60)


@dataclass
class RehabSession:
    """Record of a rehabilitation session."""

    session_id: str = ""
    patient_id: str = ""
    encounter_id: str = ""
    therapy_type: str = "PT"  # "PT" | "OT" | "ST"
    # Roster staff id of the therapist who delivered the session (Issue #3319);
    # "" when the roster has no therapist of the discipline.
    therapist_id: str = ""
    session_datetime: datetime = field(default_factory=lambda: _UNSET_DATETIME)
    duration_minutes: int = 40
    day_post_op: int = 0
    activities: list[str] = field(default_factory=list)
    patient_participation: str = "good"
    pain_score: int | None = None
    functional_progress: str = "stable"
