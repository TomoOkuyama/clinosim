"""Staff engine — v0.1-beta: basic roster generation and assignment.

Generates a minimal staff roster for a hospital and assigns staff to clinical events.
Uses locale name data for country-appropriate staff names.
"""

from __future__ import annotations

import numpy as np

from clinosim.country_profile import country_profile
from clinosim.locale.loader import load_addresses, load_names, rehab_discipline_role
from clinosim.locale.patterns import sample_pattern
from clinosim.modules._shared import select_allied_staff_id
from clinosim.modules.staff._staff_thresholds import (
    ALLIED_HEALTH_QUALIFICATION_YEAR_END_EXCLUSIVE,
    ALLIED_HEALTH_QUALIFICATION_YEAR_START,
    DEFAULT_DOCTORS_PER_DEPT,
    DEFAULT_INPATIENT_BEDS,
    DOCTORS_PER_DEPT_FIXED,
    DOCTORS_PER_ED_BED_DIVISOR,
    DOCTORS_PER_INTERNAL_MED_BED_DIVISOR,
    DOCTORS_PER_SURGERY_BED_DIVISOR,
    ED_OPD_NURSES_PER_AREA,
    EXTRA_STAFF_ROLES,
    FALLBACK_BEDS_PER_WARD,
    LAB_TECH_COUNT,
    MIN_ANESTHESIOLOGISTS,
    MIN_BEDS_PER_WARD,
    MIN_ED_PHYSICIANS,
    MIN_INTERNAL_MED_PHYSICIANS,
    MIN_NURSES_PER_WARD,
    MIN_STAFF_ID_FALLBACK,
    MIN_SURGERY_PHYSICIANS,
    NURSE_FEMALE_RATIO,
    NURSE_QUALIFICATION_YEAR_END_EXCLUSIVE,
    NURSE_QUALIFICATION_YEAR_START,
    NURSES_PER_BED_BUFFER,
    NURSES_PER_BED_DIVISOR,
    PHARMACIST_COUNT,
    PHARMACIST_QUALIFICATION_YEAR_END_EXCLUSIVE,
    PHARMACIST_QUALIFICATION_YEAR_START,
    PHYSICIAN_MALE_RATIO,
    PHYSICIAN_QUALIFICATION_YEAR_END_EXCLUSIVE,
    PHYSICIAN_QUALIFICATION_YEAR_START,
    RADIOLOGIST_COUNT,
    RADIOLOGIST_QUALIFICATION_YEAR_END_EXCLUSIVE,
    RADIOLOGIST_QUALIFICATION_YEAR_START,
    STAFF_ID_FALLBACK_MAX_EXCLUSIVE,
    STAFF_NAME_FALLBACK_PREFIX,
    SURGICAL_DEPARTMENTS,
    TECH_QUALIFICATION_YEAR_END_EXCLUSIVE,
    TECH_QUALIFICATION_YEAR_START,
)
from clinosim.types.staff import StaffMember, StaffRoster

__all__ = [
    "FALLBACK_NURSE_ID",
    "FALLBACK_PHYSICIAN_ID",
    "FALLBACK_TECH_ID",
    "StaffMember",
    "StaffRoster",
    "assign_rehab_therapist",
    "assign_staff",
    "generate_roster",
]


# Staff-ID sentinels — Issue #562. Used only when `assign_staff` finds an
# empty roster (test fixtures, smoke runs). Production paths always have a
# real ID by the time these dict.get(...)s fire. Grep-alignable so a rename
# is a one-file edit and a "reader can tell it's a fallback, not a
# deterministic ID" at every call site.
FALLBACK_PHYSICIAN_ID: str = "DR-001"
FALLBACK_NURSE_ID: str = "NS-001"
FALLBACK_TECH_ID: str = "TECH-001"


def _gen_phone(country: str, rng: np.random.Generator) -> str:
    """Generate a fake work phone number (addresses.yaml ``phone.staff_work``, Issue #3141)."""
    phone_cfg = load_addresses(country)["phone"]
    return sample_pattern(phone_cfg["staff_work"], phone_cfg, rng)


def _gen_email(staff_id: str) -> str:
    """Generate a fake work email."""
    return f"{staff_id.lower()}@hospital.example.org"


# Department code prefix for staff IDs (for readability)
APPENDED_DEPARTMENTS: frozenset[str] = frozenset({"obstetrics_gynecology"})
"""Departments whose staff are generated after the rest of the roster (Issue #2641)."""

_DEPT_PREFIX: dict[str, str] = {
    "internal_medicine": "IM",
    "cardiology": "CA",
    "pulmonology": "PU",
    "gastroenterology": "GI",
    "nephrology": "NE",
    "endocrinology": "EN",
    "neurology": "NR",
    "general_surgery": "GS",
    "orthopedics": "OR",
    "neurosurgery": "NS",
    "trauma_surgery": "TS",
    "emergency_medicine": "EM",
    "primary_care": "PC",
    "obstetrics_gynecology": "OB",
    "pediatrics": "PD",
    "anesthesiology": "AN",
}


def generate_roster(
    hospital_scale: str,
    country: str,
    rng: np.random.Generator,
    hospital_config: dict | None = None,
) -> StaffRoster:
    """Generate a staff roster scaled to hospital config.

    Uses hospital_config.available_departments and wards to distribute staff
    appropriately across departments. Each ward gets dedicated nursing staff.
    """
    roster = StaffRoster()
    hospital_config = hospital_config or {}
    available = hospital_config.get("available_departments", []) or ["internal_medicine"]
    wards_map = hospital_config.get("wards", {}) or {}
    beds_total = hospital_config.get("resource_capacity", {}).get("inpatient_beds", DEFAULT_INPATIENT_BEDS)

    def _add_physician(dept: str, idx: int, specialty: str = "") -> None:
        prefix = _DEPT_PREFIX.get(dept, dept[:2].upper())
        sex = "M" if rng.random() < PHYSICIAN_MALE_RATIO else "F"
        name, name_kana = _generate_name_pair(sex, country, rng)
        sid = f"DR-{prefix}-{idx:03d}"
        roster.members.append(
            StaffMember(
                staff_id=sid,
                name=name,
                role="physician",
                department=dept,
                specialty=specialty or dept,
                qualification_year=int(
                    rng.integers(PHYSICIAN_QUALIFICATION_YEAR_START, PHYSICIAN_QUALIFICATION_YEAR_END_EXCLUSIVE)
                ),
                sex=sex,
                phone=_gen_phone(country, rng),
                email=_gen_email(sid),
                name_phonetic=name_kana,
            )
        )

    def _add_nurse(dept: str, idx: int, ward: str) -> None:
        prefix = _DEPT_PREFIX.get(dept, dept[:2].upper())
        sex = "F" if rng.random() < NURSE_FEMALE_RATIO else "M"
        name, name_kana = _generate_name_pair(sex, country, rng)
        sid = f"NS-{prefix}-{idx:03d}"
        roster.members.append(
            StaffMember(
                staff_id=sid,
                name=name,
                role="nurse",
                department=dept,
                specialty=dept,
                ward=ward,
                qualification_year=int(
                    rng.integers(NURSE_QUALIFICATION_YEAR_START, NURSE_QUALIFICATION_YEAR_END_EXCLUSIVE)
                ),
                sex=sex,
                phone=_gen_phone(country, rng),
                email=_gen_email(sid),
                name_phonetic=name_kana,
            )
        )

    # Physicians per department (scaled with hospital size)
    # Formula: ~1 doctor per 5 beds minimum, more for internal medicine.
    # Bed-scaled special cases (IM / general_surgery / ED) are inlined
    # here; the other fixed-count departments come from DOCTORS_PER_DEPT_FIXED.
    doctors_per_dept: dict[str, int] = {
        "internal_medicine": max(MIN_INTERNAL_MED_PHYSICIANS, beds_total // DOCTORS_PER_INTERNAL_MED_BED_DIVISOR),
        "general_surgery": max(MIN_SURGERY_PHYSICIANS, beds_total // DOCTORS_PER_SURGERY_BED_DIVISOR),
        "emergency_medicine": max(MIN_ED_PHYSICIANS, beds_total // DOCTORS_PER_ED_BED_DIVISOR),
        **DOCTORS_PER_DEPT_FIXED,
    }

    # Issue #915: allied-health-only service lines (nutrition,
    # medical_social_work) are staffed by dietitians / social workers,
    # not physicians. Pre-fix, ``DEFAULT_DOCTORS_PER_DEPT`` (=2) MDs were
    # generated for these departments (DR-NU-*, DR-ME-*) but no
    # simulator path ever picks them as attending — they became
    # perpetually-unreferenced Practitioner resources. Skip physician
    # generation for these depts; the RD/MSW allied-health blocks below
    # still populate the roster with appropriate professionals.
    #
    # ``rehabilitation`` keeps its 2 rehab MDs (リハビリテーション科医 do
    # exist as attending clinicians in JP hospitals) — they get
    # referenced via the CareTeam allied-health / rehab expansion.
    #
    # ``radiology`` (Issue #2870) is staffed by the radiologists generated
    # below, not by ward physicians.
    # The list lives in the hospital config (``departments_without_physicians``,
    # Issue #3153, which adds the health-checkup unit); the default keeps a
    # config without the key on the earlier set.
    _physician_skip_depts = frozenset(
        hospital_config.get("departments_without_physicians")
        or ("nutrition", "medical_social_work", "radiology", "health_checkup")
    )

    physician_counters: dict[str, int] = {}
    for dept in available:
        if dept in _physician_skip_depts or dept in APPENDED_DEPARTMENTS:
            continue
        count = doctors_per_dept.get(dept, DEFAULT_DOCTORS_PER_DEPT)
        physician_counters[dept] = 0
        for i in range(count):
            physician_counters[dept] += 1
            _add_physician(dept, physician_counters[dept])

    # Nurses per ward (scale: ~1 nurse per 2 beds, 6 nurses min per ward)
    # Assume beds evenly split across inpatient wards
    inpatient_wards: list[tuple[str, str]] = []
    for dept, ward_list in wards_map.items():
        if dept in ("emergency_medicine", "primary_care"):
            continue
        if dept not in available or dept in APPENDED_DEPARTMENTS:
            continue
        for w in ward_list:
            if w not in ("ER", "OPD"):
                inpatient_wards.append((dept, w))

    nurse_counters: dict[str, int] = {}
    beds_per_ward = (
        max(MIN_BEDS_PER_WARD, beds_total // max(1, len(inpatient_wards)))
        if inpatient_wards
        else FALLBACK_BEDS_PER_WARD
    )
    nurses_per_ward = max(MIN_NURSES_PER_WARD, beds_per_ward // NURSES_PER_BED_DIVISOR + NURSES_PER_BED_BUFFER)
    for dept, ward in inpatient_wards:
        nurse_counters.setdefault(dept, 0)
        for _ in range(nurses_per_ward):
            nurse_counters[dept] += 1
            _add_nurse(dept, nurse_counters[dept], ward)

    # ED / OPD nurses (shared across those areas)
    for area_dept in ("emergency_medicine", "primary_care"):
        if area_dept in available:
            ward = wards_map.get(area_dept, [area_dept[:3].upper()])[0]
            for _ in range(ED_OPD_NURSES_PER_AREA):
                nurse_counters.setdefault(area_dept, 0)
                nurse_counters[area_dept] += 1
                _add_nurse(area_dept, nurse_counters[area_dept], ward)

    # Lab technicians (shared service)
    for i in range(LAB_TECH_COUNT):
        sex = "F" if i % 2 == 0 else "M"
        name, name_kana = _generate_name_pair(sex, country, rng)
        sid = f"TECH-LAB-{i + 1:03d}"
        roster.members.append(
            StaffMember(
                staff_id=sid,
                name=name,
                role="lab_technician",
                department="laboratory",
                qualification_year=int(
                    rng.integers(TECH_QUALIFICATION_YEAR_START, TECH_QUALIFICATION_YEAR_END_EXCLUSIVE)
                ),
                sex=sex,
                phone=_gen_phone(country, rng),
                email=_gen_email(sid),
                name_phonetic=name_kana,
            )
        )

    # Radiologists
    for i in range(RADIOLOGIST_COUNT):
        sex = "M" if i % 2 == 0 else "F"
        name, name_kana = _generate_name_pair(sex, country, rng)
        sid = f"DR-RAD-{i + 1:03d}"
        roster.members.append(
            StaffMember(
                staff_id=sid,
                name=name,
                role="radiologist",
                department="radiology",
                qualification_year=int(
                    rng.integers(RADIOLOGIST_QUALIFICATION_YEAR_START, RADIOLOGIST_QUALIFICATION_YEAR_END_EXCLUSIVE)
                ),
                sex=sex,
                phone=_gen_phone(country, rng),
                email=_gen_email(sid),
                name_phonetic=name_kana,
            )
        )

    # Pharmacists
    for i in range(PHARMACIST_COUNT):
        sex = "F" if i % 2 == 0 else "M"
        name, name_kana = _generate_name_pair(sex, country, rng)
        sid = f"PH-{i + 1:03d}"
        roster.members.append(
            StaffMember(
                staff_id=sid,
                name=name,
                role="pharmacist",
                department="pharmacy",
                qualification_year=int(
                    rng.integers(PHARMACIST_QUALIFICATION_YEAR_START, PHARMACIST_QUALIFICATION_YEAR_END_EXCLUSIVE)
                ),
                sex=sex,
                phone=_gen_phone(country, rng),
                email=_gen_email(sid),
                name_phonetic=name_kana,
            )
        )

    # C5-25 (Chain 3): roster expansion — multi-disciplinary staff types
    # typically present in a JP community hospital of this size. Enables
    # β-JP-1 multi-disciplinary CareTeam expansion and nutrition-order
    # emit paths downstream. Table + rationale live in
    # ``_staff_thresholds.EXTRA_STAFF_ROLES``.
    for role, prefix, dept, count, female_ratio in EXTRA_STAFF_ROLES:
        for i in range(count):
            sex = "F" if rng.random() < female_ratio else "M"
            name, name_kana = _generate_name_pair(sex, country, rng)
            sid = f"{prefix}-{i + 1:03d}"
            roster.members.append(
                StaffMember(
                    staff_id=sid,
                    name=name,
                    role=role,
                    department=dept,
                    qualification_year=int(
                        rng.integers(
                            ALLIED_HEALTH_QUALIFICATION_YEAR_START,
                            ALLIED_HEALTH_QUALIFICATION_YEAR_END_EXCLUSIVE,
                        )
                    ),
                    sex=sex,
                    phone=_gen_phone(country, rng),
                    email=_gen_email(sid),
                    name_phonetic=name_kana,
                )
            )

    # Anesthesiology team (Issue #2068). Generated last so every roster draw
    # above, and therefore every existing staff member, is unchanged.
    if "anesthesiology" in roster_departments(hospital_config):
        operating_rooms = int(hospital_config.get("resource_capacity", {}).get("operating_rooms", 0) or 0)
        for idx in range(1, max(MIN_ANESTHESIOLOGISTS, operating_rooms) + 1):
            _add_physician("anesthesiology", idx)

    # Departments added after the roster layout was fixed (Issue #2641:
    # obstetrics). Generated last, like anesthesiology, so every draw above —
    # and every existing staff member — is unchanged.
    for dept in (d for d in available if d in APPENDED_DEPARTMENTS):
        physician_counters[dept] = 0
        for _ in range(doctors_per_dept.get(dept, DEFAULT_DOCTORS_PER_DEPT)):
            physician_counters[dept] += 1
            _add_physician(dept, physician_counters[dept])
        nurse_counters.setdefault(dept, 0)
        for ward in (w for w in wards_map.get(dept, []) if w not in ("ER", "OPD")):
            for _ in range(nurses_per_ward):
                nurse_counters[dept] += 1
                _add_nurse(dept, nurse_counters[dept], ward)

    return roster


def scoped_nurses(roster: StaffRoster, *, ward: str = "", department: str = "") -> list[StaffMember]:
    """Nurses of ``ward``, else of ``department``, else every nurse (Issue #2700).

    Scoping keeps a patient's nurse on the patient's own ward / clinic, and
    keeps assignments stable when another department's staff are added.
    """
    nurses = roster.get_by_role("nurse")
    for match in (
        [m for m in nurses if ward and m.ward == ward],
        [m for m in nurses if department and m.department == department],
    ):
        if match:
            return match
    return nurses


def assign_ed_physician(roster: StaffRoster, stay_id: str) -> str:
    """Roster id of the emergency physician who attends the ED phase of the
    stay ``stay_id`` (admitted through the ED), ``""`` when the roster has no
    emergency physician (Issue #3874).

    A stable rendezvous pick of ``stay_id`` over the ED pool
    (:func:`clinosim.seeding.rendezvous_pick`), so it draws from no RNG stream
    and every record naming the ED phase's physician (the bridge Encounter's
    participant, the ED physician note's author) resolves to the same person.
    """
    from clinosim.seeding import id_hashes, rendezvous_pick

    pool = sorted(m.staff_id for m in roster.get_by_role("physician", "emergency_medicine"))
    if not pool:
        return ""
    return pool[rendezvous_pick(f"ed-physician:{stay_id}", pool, id_hashes(pool))]


def assign_rehab_therapist(roster: StaffRoster, therapy_type: str, encounter_id: str) -> str:
    """Roster id of the therapist delivering ``therapy_type`` (PT / OT / ST)
    on ``encounter_id``, ``""`` when the roster has none (Issue #3319).

    Deterministic per (discipline, encounter) and RNG-free
    (``select_allied_staff_id``), so one stay keeps one therapist per discipline
    and it is the same person the encounter's CareTeam lists.
    """
    role = rehab_discipline_role(therapy_type)
    if not role:
        return ""
    return select_allied_staff_id([m.staff_id for m in roster.get_by_role(role)], role, encounter_id)


def assign_staff(
    event_type: str,
    department: str,
    roster: StaffRoster,
    rng: np.random.Generator,
) -> dict[str, str]:
    """Assign staff to a clinical event. Returns {role_in_event: staff_id}."""
    assignments: dict[str, str] = {}

    match event_type:
        case "admission" | "rounds" | "discharge":
            # Try specialty-specific match first, then specialty match, then any physician
            # A radiology visit (screening mammogram, Issue #2870) is the
            # radiologist's.
            physicians = roster.get_by_role("physician", department) or roster.get_by_role("radiologist", department)
            if not physicians:
                # Match by specialty (e.g., cardiology → physician with specialty=cardiology)
                physicians = [
                    m
                    for m in roster.members
                    if m.role == "physician" and (m.specialty == department or department in m.specialty)
                ]
            if not physicians:
                # Fall back to any physician (anesthesiologists do not take
                # ward patients)
                physicians = [m for m in roster.get_by_role("physician") if m.department != "anesthesiology"]
            if physicians:
                assignments["attending_physician"] = rng.choice(physicians).staff_id
            nurses = roster.get_by_role("nurse", department)
            if not nurses:
                nurses = roster.get_by_role("nurse")
            if nurses:
                assignments["primary_nurse"] = rng.choice(nurses).staff_id

        case "lab_collection" | "lab_result":
            techs = roster.get_by_role("lab_technician")
            if techs:
                assignments["performing_technician"] = rng.choice(techs).staff_id

        case "imaging_interpretation":
            rads = roster.get_by_role("radiologist")
            if rads:
                assignments["interpreting_radiologist"] = rng.choice(rads).staff_id

        case "medication_administration":
            nurses = roster.get_by_role("nurse", department)
            if nurses:
                assignments["administering_nurse"] = rng.choice(nurses).staff_id

    return assignments


def roster_departments(hospital_config: dict) -> list[str]:
    """Departments that have staff on the roster: the configured ones plus
    anesthesiology when the hospital operates (Issue #2068). Facility output
    emits an Organization for each, so every PractitionerRole resolves."""
    available = list(hospital_config.get("available_departments", []) or [])
    if "anesthesiology" not in available and any(dept in available for dept in SURGICAL_DEPARTMENTS):
        available.append("anesthesiology")
    return available


def sample_surgical_team(roster: StaffRoster, department: str, rng: np.random.Generator) -> tuple[str, str]:
    """Return ``(surgeon_id, anesthesiologist_id)`` for an operation (Issue #2068).

    The surgeon comes from the owning department when it is a surgical one,
    else from general surgery, else any non-anesthesiology physician. The
    anesthesiologist comes from anesthesiology, else from the remaining
    physicians other than the surgeon. One ``rng.choice`` per role.
    """
    physicians = roster.get_by_role("physician")
    surgeons = [m for m in physicians if department in SURGICAL_DEPARTMENTS and m.department == department]
    if not surgeons:
        surgeons = [m for m in physicians if m.department == "general_surgery"]
    if not surgeons:
        surgeons = [m for m in physicians if m.department != "anesthesiology"]
    surgeon_id = str(rng.choice(surgeons).staff_id) if surgeons else ""
    anesthetists = [m for m in physicians if m.department == "anesthesiology"]
    if not anesthetists:
        anesthetists = [m for m in physicians if m.staff_id != surgeon_id]
    anesthesiologist_id = str(rng.choice(anesthetists).staff_id) if anesthetists else surgeon_id
    return surgeon_id, anesthesiologist_id


def _generate_name(sex: str, country: str, rng: np.random.Generator) -> str:
    """Generate a staff name using locale name data. Kanji-only string; see
    ``_generate_name_pair`` for the (kanji, kana) tuple used by JP rosters."""
    kanji, _kana = _generate_name_pair(sex, country, rng)
    return kanji


def _generate_name_pair(sex: str, country: str, rng: np.random.Generator) -> tuple[str, str]:
    """Generate (kanji, kana) name pair for staff.

    C2-19 continuation: JP roster gen now returns the
    kana reading alongside the kanji so ``StaffMember.name_phonetic`` can be
    populated and downstream FHIR emit adds the SYL (syllabic) HumanName
    entry required by JP Core Practitioner. Non-JP rosters return kana="".
    """
    names_data = load_names(country)
    surnames = names_data.get("surnames", [])
    given_key = "given_names_male" if sex == "M" else "given_names_female"
    givens = names_data.get(given_key, [])

    if not surnames or not givens:
        return f"{STAFF_NAME_FALLBACK_PREFIX}{rng.integers(MIN_STAFF_ID_FALLBACK, STAFF_ID_FALLBACK_MAX_EXCLUSIVE)}", ""

    # Preserve existing RNG stream ordering: rng.choice on the kanji list
    # (as before), then look up the kana column via the same index. Keeping
    # the same rng call preserves byte-diff for existing goldens.
    surname_list = [s.get("kanji", s.get("name", "")) for s in surnames]
    given_list = [g.get("kanji", g.get("name", "")) for g in givens]
    surname_kanji = str(rng.choice(surname_list))
    given_kanji = str(rng.choice(given_list))
    surname_kana = ""
    given_kana = ""
    for s in surnames:
        if s.get("kanji", s.get("name", "")) == surname_kanji:
            surname_kana = s.get("kana", "")
            break
    for g in givens:
        if g.get("kanji", g.get("name", "")) == given_kanji:
            given_kana = g.get("kana", "")
            break

    # Issue #3141: written order from the country profile; only names with a
    # reading (the JP names.yaml kana column) get a phonetic form.
    formats = country_profile(country).formats
    kanji = " ".join(formats.name_parts(surname_kanji, given_kanji))
    kana = " ".join(formats.name_parts(surname_kana, given_kana)) if (surname_kana and given_kana) else ""
    return kanji, kana
