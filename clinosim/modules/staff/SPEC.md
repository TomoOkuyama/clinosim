# staff — Healthcare Staff Generation & Assignment

## Purpose
Generate the hospital's staff roster once per run (physicians, nurses, laboratory technicians, radiologists, pharmacists and allied-health staff, each with a name, sex, qualification year, department, work phone and email) and assign roster members to clinical events, so that the records carry a plausible "who did this" and every staff reference resolves to a roster member. The roster becomes the FHIR `Practitioner` and `PractitionerRole` resources.

## Inputs
- `hospital_scale` (`str`), `country` (`"JP"` or `"US"`) and a numpy `Generator` for `generate_roster`.
- `hospital_config` (the validated hospital configuration dict, see [`facility`](../facility/SPEC.md)): `available_departments`, `wards`, `departments_without_physicians`, `resource_capacity.inpatient_beds` and `resource_capacity.operating_rooms`. Without it, the roster has one department (`internal_medicine`), no ward nurses, and is sized for `DEFAULT_INPATIENT_BEDS` (50) beds.
- Locale name pools (`clinosim/locale/<cc>/names.yaml`) and the staff work-phone pattern (`addresses.yaml`).

## Outputs
- `StaffRoster` (`clinosim/types/staff.py`): a list of `StaffMember` with `get_by_role(role, department="")` and `get_by_id(staff_id)`. A `StaffMember` carries `staff_id`, `name`, `role`, `department`, `specialty`, `qualification_year`, `sex`, `phone`, `email`, `ward` (nurses) and `name_phonetic` (the kana reading of a JP name, empty for US).
- `assign_staff(...)`: a dict of role in the event to `staff_id`.

## Dependencies
- Reads the hospital configuration produced by `facility` (as a dict) and the country locale name data. No other `clinosim.modules.*` import for generation.

## Internal Design

All code is in `clinosim/modules/staff/engine.py`; every count, divisor and range is a named constant in `_staff_thresholds.py`. The roster is generated at the start of a run from its own random stream (a phase generator keyed `roster`), then queried; nothing changes over the simulated period.

## Confirmed Specifications

### 1. Roster generation (`generate_roster`)

Staff IDs are `<prefix>-<department code>-<n>` for physicians and nurses (`DR-IM-001`, `NS-IM-001`; the department code is a two-letter code from a table in `engine.py`, or the first two letters of the department id upper-cased), and fixed forms for the others. Generation order is fixed so that adding a department does not change earlier staff.

Physicians per department in `available_departments` (departments in `departments_without_physicians` get none; its default is nutrition, medical social work, radiology, health checkup):

| Department | Count |
|---|---|
| `internal_medicine` | `max(4, inpatient_beds // 8)` |
| `general_surgery` | `max(2, inpatient_beds // 50)` |
| `emergency_medicine` | `max(3, inpatient_beds // 12)` |
| `nephrology`, `endocrinology` | 1 |
| `cardiology`, `pulmonology`, `gastroenterology`, `neurology`, `orthopedics`, `neurosurgery`, `trauma_surgery`, `primary_care` | 2 |
| any other department (rehabilitation, oncology, psychiatry, obstetrics and gynecology, and so on) | 2 |

Obstetrics and gynecology is generated after everyone else, with its ward nurses.

Nurses: one pool per ward listed under a department in `available_departments`, other than the emergency and primary care departments and the wards named `ER` and `OPD` (so the outpatient oncology line `OPD-ONC` counts as a ward). The beds per ward are `max(6, inpatient_beds // number_of_wards)` (10 when there is no such ward), and each ward gets `max(6, beds_per_ward // 2 + 3)` nurses. The obstetrics and gynecology wards (maternity and nursery) are left out of the ward count and get the same nurses per ward, generated last. The emergency department and primary care get 5 nurses each, on their first ward. Nurse IDs count up within the department; a nurse's `ward` is the ward it was generated for.

Fixed shared staff, independent of scale: 10 laboratory technicians (`TECH-LAB-001`..), 4 radiologists (`DR-RAD-001`..), 8 pharmacists (`PH-001`..), and the allied-health table `EXTRA_STAFF_ROLES`: 4 physical therapists, 2 occupational therapists, 2 speech therapists, 2 medical social workers, 3 dietitians.

Anesthesiology: when any of `general_surgery`, `orthopedics`, `neurosurgery`, `trauma_surgery`, `obstetrics_gynecology` is available, an anesthesiology department is added to the roster with `max(2, operating_rooms)` physicians (`roster_departments` returns the configured departments plus `anesthesiology`; the FHIR facility output uses it so each practitioner's department has an Organization).

Attributes: physician sex is male with probability 0.65, nurse sex female with probability 0.85; laboratory technicians alternate F/M, radiologists M/F, pharmacists F/M; allied-health sex is drawn with the female ratio of its row. Qualification years are uniform in `[1985, 2020)` for physicians, `[1995, 2023)` nurses, `[2000, 2023)` laboratory technicians and pharmacists, `[1990, 2015)` radiologists, `[2005, 2023)` allied health. The work phone comes from the country's `addresses.yaml` pattern; the email is `<staff_id in lower case>@hospital.example.org`. A name is a surname and a given name drawn from the locale pools; the order and separator follow the country profile; a JP name also gets its kana reading. If the pools are empty the name is `Staff-<4 digits>`.

Resulting roster sizes of the three shipped hospitals (JP, the count does not depend on the seed): small 13 physicians and 34 nurses (82 staff in total); medium 28 physicians and 64 nurses (127 in total); large 72 physicians and 164 nurses (271 in total).

### 2. Assignment (`assign_staff(event_type, department, roster, rng)`)

Each call draws uniformly (`rng.choice`) from the matching pool and returns only the roles for which a pool exists.

| `event_type` | Returned keys | Pool |
|---|---|---|
| `admission`, `rounds`, `discharge` | `attending_physician` | physicians of `department`, else radiologists of `department`, else physicians whose `specialty` is or contains `department`, else any physician outside anesthesiology |
| | `primary_nurse` | nurses of `department`, else any nurse |
| `lab_collection`, `lab_result` | `performing_technician` | any laboratory technician |
| `imaging_interpretation` | `interpreting_radiologist` | any radiologist |
| `medication_administration` | `administering_nurse` | nurses of `department` (no key if the department has none) |

Other event types return an empty dict. Callers use the `FALLBACK_PHYSICIAN_ID` (`DR-001`), `FALLBACK_NURSE_ID` (`NS-001`) and `FALLBACK_TECH_ID` (`TECH-001`) when the key is missing, which happens for an empty roster (test fixtures) or, for `medication_administration`, a department with no nurses.

Other selectors in the module:
- `select_surgical_team(roster, department, rng)` returns `(surgeon_id, anesthesiologist_id)`: the surgeon is drawn from the department when it is a surgical one, else from general surgery, else from any non-anesthesiology physician; the anesthesiologist from anesthesiology, else from the remaining physicians.
- `scoped_nurses(roster, ward=, department=)` returns the nurses of the ward, else of the department, else all nurses.
- `assign_ed_physician(roster, stay_id)` picks the emergency physician of a stay by a stable hash of the stay id, using no random stream, so every record that names the ED physician resolves to the same person.
- `assign_rehab_therapist(roster, therapy_type, encounter_id)` picks the therapist of a discipline (PT / OT / ST) by a stable hash of the encounter id, so one stay keeps one therapist per discipline.

An inpatient admission assigns its attending and primary nurse once; later records of the stay use the same attending. Nothing in the module checks whether the chosen person would be on duty at the event time.

## Not implemented

Earlier drafts of this specification described a staff simulation that does not exist. The code has none of the following:

- a `HospitalProfile` input, `StaffProfile`, `StaffAssignment`, `StaffLifecycleEvent` or `ShiftSchedule` type;
- staff credentials, subspecialties, expertise areas, `active_period` and schedule patterns; a staff member has only the fields listed above;
- the roles charge nurse, NP, fellow, resident, midwife, neonatologist and case manager; the roles are `physician`, `nurse`, `lab_technician`, `radiologist`, `pharmacist`, `physical_therapist`, `occupational_therapist`, `speech_therapist`, `medical_social_worker`, `dietitian`;
- shift schedules, on-call rotation, weekend and holiday coverage of attending physicians, the July / April rotation effect, and an assignment that checks that the person is on duty (the hospital's shift staffing levels in [`facility`](../facility/SPEC.md) change waiting times, not who is named);
- hiring, retirement, transfer, leave and turnover events;
- workload-balanced or subspecialty-matched attending selection, consultant assignment with follow-up continuity, and nurse-to-patient ratios by unit type (the nurse count per ward is the formula above);
- country-specific title hierarchies (教授 / 准教授 and the like; Attending / Fellow / Resident).

## Design Notes
- Staff are generated once; the attending of an admission is chosen once and kept for the stay, which keeps authorship consistent across the notes, orders and discharge summary of an encounter.
- Name, phone and email are synthetic: the email domain is the reserved `example.org`.
- The roster is a single source of staff identity: the simulator, the nursing primary-nurse selection, medication administration and the FHIR practitioner output all read the same `StaffRoster`.
