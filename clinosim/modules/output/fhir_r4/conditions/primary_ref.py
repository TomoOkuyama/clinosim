"""Resolve the Condition.id representing an encounter's primary reason.

Single source of truth so every downstream emitter (Encounter.reasonReference,
Encounter.diagnosis[].condition, Procedure.reasonReference,
MedicationRequest.reasonReference, …) points at the SAME Condition.

## Rule

Given an encounter with a `clinical_diagnosis.discharge_diagnosis_code` (or
admission fallback), compare its 3-char ICD base against the patient's
`chronic_conditions[].code` bases:

- **Match** — encounter's primary is a documented chronic problem
  (HTN follow-up, DM control visit, HF exacerbation admission, …). Return
  the patient-scoped chronic Condition id (`cond-chronic-{patient}-{ICD code}`).
  The chronic Condition already models the ongoing disease; emitting a
  parallel `cond-{enc}-primary` would duplicate the row and can drift ICD
  granularity (I50 vs I50.9) across the two entries.
- **No match** — genuine acute problem (Z-code screening, new fracture,
  Ω infection). Return the encounter-scoped id (`cond-{enc}-primary`)
  that `_build_conditions` will emit as a fresh Condition.
- **No dx** — fall back to the encounter-scoped id; caller shape stays
  compatible with existing behaviour.

## FHIR alignment

Role of a Condition WITHIN an encounter (DD / CM / CC / AD) is expressed by
`Encounter.diagnosis[].use`, not by adding a second Condition.category coding.
So the chronic Condition keeps its `problem-list-item` category and takes on
the encounter-DD role purely through `Encounter.diagnosis[0].condition + use=DD`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from clinosim.codes import system_key_for
from clinosim.locale.icd10_form import icd10_emit_code
from clinosim.locale.loader import map_diagnosis_code
from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.modules.output.fhir_r4.lib.ids import (
    derive_opaque_id,
    structural_key_system,
)
from clinosim.modules.population.condition_mutex import (
    principal_code_for_problem_list,
    redundant_uncomplicated_diabetes_indices,
)

# === Issue #854 Bucket B (PR-condition): opaque Condition.id ===
# Same pattern as PR #357 / #863 / #867 / #868 / #869 / #878 / #879 /
# #880 / #881 / #882. The Condition family has 2 structural-key shapes
# (both pre-#854 id bodies without the ``cond-`` prefix) — the resolver
# hashes whichever key the caller composes:
#   - encounter-primary: ``{encounter_id}-primary`` (or ``{patient_id}-primary``
#     when the encounter is missing an id — fallback used by outpatient /
#     partial-record paths).
#   - chronic: ``chronic-{patient_id}-{ICD code}`` (patient-scoped so
#     duplicated per-encounter emits collapse via the write() dedup).
#
# PUBLIC constants so downstream readers (Encounter.diagnosis[] walkers,
# reasonReference readers across MR / Procedure / SR / DR, future audit
# tooling) can import them for identifier-based lookup without string-
# parsing the (now opaque) ``.id``.
CONDITION_ID_PREFIX = "cond-"
CONDITION_KEY_SYSTEM = structural_key_system("condition-key")


def _resolve_condition_id(structural_key: str) -> str:
    """Return the FHIR Condition.id for a Condition (Issue #854 Bucket B).

    Shape: ``cond-{sha256(structural_key)[:12]}`` = 17 chars, fixed. The
    ``cond-`` prefix retains the human-recognisable identity (URLs like
    ``/Condition/cond-<hex>`` read as a Condition at a glance) —
    consistent with the sibling resolvers introduced in
    PR #863 / #867 / #868 / #869 / #878 / #879 / #880 / #881 / #882.

    Structural keys (pre-#854 id body without ``cond-`` prefix):
    - encounter-primary: ``{encounter_id}-primary`` (or
      ``{patient_id}-primary`` when the encounter has no id).
    - chronic problem-list: ``chronic-{patient_id}-{ICD code}`` (``-n{rank}``
      for the second and later entries of the same code; Issue #4392).

    Every cross-reference reader either funnels through
    :func:`primary_condition_ref` / :func:`primary_condition_ref_from_codes`
    (which apply this resolver internally) or, when it composes the
    structural key locally (chronic-list walker, composition builder),
    calls :func:`chronic_condition_id` / :func:`encounter_primary_condition_id`
    below — never string-parses the id.
    """
    return derive_opaque_id(CONDITION_ID_PREFIX, structural_key)


def encounter_primary_condition_key(patient_id: str, encounter_id: str) -> str:
    """Structural key for an encounter's primary-diagnosis Condition."""
    if encounter_id:
        return f"{encounter_id}-primary"
    return f"{patient_id}-primary"


def chronic_condition_key(patient_id: str, code: str, rank: int = 0) -> str:
    """Structural key for a chronic-condition list entry: ``chronic-{patient}-{ICD code}``.

    ``rank`` is the entry's rank among those of the same code (0 for the first,
    which adds no suffix); neither depends on the entry's position among the
    patient's other chronic conditions (Issue #4392).
    """
    key = f"chronic-{patient_id}-{code}"
    return f"{key}-n{rank}" if rank else key


# Issue #4644 / #4648: a record that lists ``Z99.2`` (dependence on renal dialysis)
# states the CKD problem ``N18`` as ``N18.6`` (end stage renal disease; JP folds it
# to ``N18.5``). The end-stage problem is its own Condition (its id follows the
# code ``N18.6``) with its own onset, so a record before the dialysis began keeps
# the staged ``N18`` Condition and only the records from then on reference the new one.
DIALYSIS_STATUS_CODE = "Z99.2"
DIALYSIS_CKD_SOURCE_CODE = "N18"
DIALYSIS_CKD_CODE = "N18.6"


def end_stage_aware_codes(codes: list[str]) -> list[str]:
    """The chronic-condition codes of one record as the Conditions are keyed: the
    ``N18`` entry of a record that lists ``Z99.2`` is ``N18.6``."""
    if DIALYSIS_STATUS_CODE not in codes:
        return list(codes)
    return [DIALYSIS_CKD_CODE if c == DIALYSIS_CKD_SOURCE_CODE else c for c in codes]


def problem_codes_for_coding(record_codes: Sequence[str], first_seen: Mapping[str, str]) -> list[str]:
    """The patient's problem-list codes: this record's codes, then the codes of the patient's other records that this
    record may read (the keys of ``first_seen``, Issue #3826; ``ExportFacts.first_seen_for``). A Condition of the
    problem list is one resource per patient (the first record's copy is the one kept), so a code ICD-10-CM combines
    with a later-recorded one (US hypertension with kidney disease first recorded in a later record, Issue #5089) is
    chosen from the whole list, in every record."""
    extra = [c for c in first_seen if c and not c.startswith("birth:") and c not in record_codes]
    return [*record_codes, *extra]


def chronic_condition_ranks(codes: list[str]) -> list[int]:
    """Rank of each chronic-condition code among the entries of the same code."""
    seen: dict[str, int] = {}
    ranks: list[int] = []
    for code in codes:
        ranks.append(seen.get(code, 0))
        seen[code] = ranks[-1] + 1
    return ranks


def encounter_admission_condition_key(patient_id: str, encounter_id: str) -> str:
    """Structural key for an encounter's admission-diagnosis Condition.

    Issue #912: emitted alongside the encounter-primary (discharge) Condition
    when the admission diagnosis differs from both the discharge diagnosis and
    every chronic Condition of the patient — so ``Encounter.reasonCode`` has a
    concrete linked ``Condition`` in ``Encounter.diagnosis[]`` rather than a
    text-only mismatch.
    """
    if encounter_id:
        return f"{encounter_id}-admission"
    return f"{patient_id}-admission"


def encounter_primary_condition_id(patient_id: str, encounter_id: str) -> str:
    """Return the opaque Condition.id for an encounter's primary diagnosis."""
    return _resolve_condition_id(encounter_primary_condition_key(patient_id, encounter_id))


def chronic_condition_id(patient_id: str, code: str, rank: int = 0) -> str:
    """Return the opaque Condition.id for a chronic condition of ``code``."""
    return _resolve_condition_id(chronic_condition_key(patient_id, code, rank))


def chronic_condition_ids(patient_id: str, codes: list[str]) -> list[str]:
    """The opaque Condition.id of every entry of the patient's chronic-condition code list.

    The one place a list position is turned into an id: the entry's id follows
    its code and its rank among the same code, so it survives another entry being
    added or removed (Issue #4392).
    """
    codes = end_stage_aware_codes(codes)
    return [chronic_condition_id(patient_id, c, r) for c, r in zip(codes, chronic_condition_ranks(codes))]


def encounter_admission_condition_id(patient_id: str, encounter_id: str) -> str:
    """Return the opaque Condition.id for an encounter's admission diagnosis
    (Issue #912). See :func:`encounter_admission_condition_key`."""
    return _resolve_condition_id(encounter_admission_condition_key(patient_id, encounter_id))


def encounter_secondary_condition_key(patient_id: str, encounter_id: str, idx: int) -> str:
    """Structural key for an encounter's secondary-diagnosis Condition
    (Issue #1307). Emitted from
    ``clinical_diagnosis.working_diagnoses[i]`` entries — pregnancy
    complications (O14 / O24 / O42 / O60 / O64), in-hospital complications
    (``simulator/engine.py::_record_complication_on_active_encounter``),
    and any future secondary-Dx source that lands on that list.

    Encounter-scoped (like the primary + admission keys) with a
    zero-padded index so per-encounter dedup collapses re-emits and each
    secondary entry keeps a stable, referenceable id.
    """
    base = encounter_id or patient_id
    return f"{base}-secondary-{idx:02d}"


def encounter_secondary_condition_id(patient_id: str, encounter_id: str, idx: int) -> str:
    """Return the opaque Condition.id for the ``idx``-th
    ``working_diagnoses`` secondary Condition on this encounter
    (Issue #1307). See :func:`encounter_secondary_condition_key`."""
    return _resolve_condition_id(encounter_secondary_condition_key(patient_id, encounter_id, idx))


def is_general_code(code: str) -> bool:
    """True for a general diagnosis code: the bare category (``N18``) or an unspecified ``.9`` form (``F32.9``).

    The one definition both directions of the visit/problem-list rule read (Issues #4879, #4891).
    """
    return bool(code) and (code == _icd_base(code) or code.endswith(".9"))


def specific_problem_code(visit_dx_code: str, chronic_condition_codes: list[str] | None) -> str:
    """The problem-list code a generic visit diagnosis stands for, else ``visit_dx_code`` itself (Issue #4879).

    A visit that names its disease by the generic family code (the bare category ``N18`` or an
    unspecified ``.9`` form such as ``F32.9``) while the problem list holds a more specific code of
    the same family (N18.6 end stage renal disease, F32.2) is about that problem; it is not a new,
    less specific diagnosis. A visit code that is itself specific (J44.1 beside J44) is a Condition
    of its own (Issue #4891, ``_matching_chronic_index``) and stays as it is. The two rules are the
    two directions of one: the general code of a pair is the problem-list entry, the specific code
    is the Condition that says more.
    """
    base = _icd_base(visit_dx_code)
    if not base or not is_general_code(visit_dx_code):
        return visit_dx_code
    for code in chronic_condition_codes or []:
        if code and code != visit_dx_code and _icd_base(code) == base and code != base and not code.endswith(".9"):
            return code
    return visit_dx_code


def needs_admission_diagnosis_condition(
    admit_dx_code: str,
    primary_dx_code: str,
    chronic_condition_codes: list[str] | None,
    *,
    primary_merged: bool | None = None,
) -> bool:
    """Return True when the admission dx should be emitted as its own Condition.

    Issue #912 invariant: ``Encounter.reasonCode`` (which encodes
    ``admit_dx_code``) MUST have a matching ``Condition`` referenced from
    ``Encounter.diagnosis[]``. The encounter-primary Condition encodes the
    discharge dx (``primary_dx_code``) and any chronic Conditions encode the
    patient's ongoing problems. When ``admit_dx_code`` matches none of those,
    the reason is orphaned — pre-fix 45.4% of IMP encounters (Issue #912
    reproduction).

    Fix: emit an extra Condition for the admission dx and reference it as
    ``diagnosis[].use = AD``. Returns False when the admission code already
    round-trips via the primary or chronic Conditions (no fabrication needed).

    ## Chronic-primary suppression awareness

    ``_build_conditions`` suppresses the encounter-primary Condition when the
    primary matches a chronic entry (``_matching_chronic_index``: identical code,
    or a general visit code) — the
    chronic Condition then carries the encounter diagnosis. In that case the
    codes actually present in ``Encounter.diagnosis[]`` are the chronic codes
    only, NOT ``primary_dx_code``. Example: COPD-exacerbation admission emits
    ``admit_dx=J44.1``, ``primary_dx=J44.1``, chronic=[``J44``] keeps the
    encounter-primary J44.1 Condition since Issue #4891 (a specific visit code
    is not merged), so no admission Condition is needed; a general primary
    (``I50.9`` beside ``I50``) is merged and the chronic code is what appears in
    ``diagnosis[]``. So the check compares ``admit_dx`` against the set of
    codes actually emitted, not against ``primary_dx_code`` alone.

    Codes are compared exact-match — chronic Conditions emit their raw
    ``chronic_conditions[].code`` and the encounter-primary Condition emits
    ``primary_dx_code`` (both via ``map_diagnosis_code`` for locale). Callers
    should pre-map both inputs before calling; JP mapping is identity for WHO
    codes so raw-input calls still work in most cases.
    """
    if not admit_dx_code:
        return False
    chronic_codes = [c for c in (chronic_condition_codes or []) if c]
    # Issue #4879: a generic admission code beside a more specific problem of its family is that problem.
    if specific_problem_code(admit_dx_code, chronic_codes) != admit_dx_code:
        return False
    # Codes actually emitted as Conditions in this patient's record.
    codes_in_conditions: set[str] = set(chronic_codes)
    # Encounter-primary Condition is emitted only when it does NOT merge into a
    # chronic entry (see ``is_chronic_primary`` / ``_build_conditions``).
    # ``primary_merged`` lets a caller that passes locale-mapped codes supply the
    # merge decision made on the raw codes (mapping changes granularity, e.g.
    # a bare chronic ``J44`` becomes ``J44.9``).
    if primary_merged is None:
        primary_merged = _matching_chronic_index(primary_dx_code or "", chronic_codes) is not None
    if primary_dx_code and not primary_merged:
        codes_in_conditions.add(primary_dx_code)
    if admit_dx_code in codes_in_conditions:
        return False
    return True


def _icd_base(code: str) -> str:
    """Return the 3-char ICD-10 base (before the dot)."""
    return code.split(".")[0] if code else ""


def _matching_chronic_index(primary_dx_code: str, chronic_codes: list[str]) -> int | None:
    """Index of the chronic code a primary diagnosis merges into, or None.

    A primary merges into a chronic problem-list entry when the codes are
    identical, or when the primary is a general code (the bare 3-character
    category or the unspecified ``.9`` form, ``is_general_code``) of a family the
    patient already carries: primary ``I50.9`` / chronic ``I50`` or ``I50.5``,
    primary ``I50`` / chronic ``I50.9``. A primary that is more specific than the
    entry is a Condition of its own and never merges (Issue #4891): chronic
    ``J44`` / primary ``J44.1``, ``F32`` / ``F32.2``, ``E11`` / ``E11.10``. So do
    two distinct specific codes of one category (chronic E11.9 / primary E11.65,
    Issue #3333). Whether that Condition is an episode or a refinement of the
    problem is ``visit_diagnosis_refinement.yaml``.
    """
    # Issue #3873: a redundant E11.9 is not an emitted problem-list entry, so a
    # visit whose principal is E11.9 resolves to the patient's complication
    # code and no primary ever merges into the suppressed entry.
    redundant = redundant_uncomplicated_diabetes_indices(chronic_codes)
    if redundant:
        primary_dx_code = principal_code_for_problem_list(primary_dx_code, chronic_codes)
    base = _icd_base(primary_dx_code)
    if not base:
        return None
    for i, c_code in enumerate(chronic_codes):
        if c_code == primary_dx_code and i not in redundant:
            return i
    if not is_general_code(primary_dx_code):
        return None
    for i, c_code in enumerate(chronic_codes):
        if i not in redundant and _icd_base(c_code) == base:
            return i
    return None


def indication_chronic_index(indication_code: str, chronic_codes: list[str]) -> int | None:
    """Index of the problem-list entry a procedure's indication code is about, or None (Issue #4891).

    A procedure done for the ongoing disease (C18.7 surveillance beside the problem C18) points at that
    disease's problem-list Condition even when the indication is more specific than the entry: the match
    is the visit rule (``_matching_chronic_index``), else the first entry of the same family. The visit
    diagnosis rule itself is unchanged: a specific visit code is a Condition of its own.
    """
    idx = _matching_chronic_index(indication_code, chronic_codes)
    if idx is not None:
        return idx
    base = _icd_base(indication_code)
    if not base:
        return None
    redundant = redundant_uncomplicated_diabetes_indices(chronic_codes)
    for i, c_code in enumerate(chronic_codes):
        if i not in redundant and _icd_base(c_code) == base:
            return i
    return None


def primary_merges_into_chronic(primary_dx_code: str, chronic_condition_codes: list[str] | None) -> bool:
    """True when the primary dx is carried by an existing chronic Condition."""
    return _matching_chronic_index(primary_dx_code or "", [c for c in (chronic_condition_codes or []) if c]) is not None


def _chronic_codes_of(record: dict) -> list[str]:
    """The ICD codes of ``patient.chronic_conditions``, in list order."""
    chronics = (record.get("patient") or {}).get("chronic_conditions", []) or []
    return [str(chronic if isinstance(chronic, str) else (_o(chronic, "code", "") or "")) for chronic in chronics]


def _chronic_index_for_primary(record: dict, primary_dx_code: str) -> int | None:
    """Return the 0-based index into `patient.chronic_conditions` that the
    primary diagnosis merges into (exact code, else same ICD base). None if no
    match.
    """
    return _matching_chronic_index(primary_dx_code, _chronic_codes_of(record))


def primary_condition_ref(record: dict, patient_id: str, encounter_id: str) -> str:
    """Return the Condition.id that represents THIS encounter's primary reason.

    Chronic-primary encounters (dx base matches a chronic) resolve to the
    patient-scoped chronic Condition id. All other encounters resolve to
    the encounter-scoped `cond-{enc}-primary` id.

    The returned id is used verbatim in `Condition/<id>` references — the
    Condition itself is emitted (or not, when merging into a chronic)
    by `_build_conditions`.
    """
    dx = record.get("clinical_diagnosis", {}) or {}
    dx_code = dx.get("discharge_diagnosis_code") or dx.get("admission_diagnosis_code", "") or ""
    idx = _chronic_index_for_primary(record, str(dx_code))
    if idx is not None:
        return chronic_condition_ids(patient_id, _chronic_codes_of(record))[idx]
    return encounter_primary_condition_id(patient_id, encounter_id)


def primary_condition_ref_from_codes(
    primary_dx_code: str,
    chronic_condition_codes: list[str] | None,
    patient_id: str,
    encounter_id: str,
) -> str:
    """Variant of `primary_condition_ref` for callers that already have
    `primary_dx_code` + `chronic_condition_codes` extracted (encounter
    builder, encounter-scoped procedure/order builders).

    Same rule: match encounter dx base against chronic bases; on match
    return `cond-chronic-{patient}-{code}` (the id of the matched
    entry of the passed chronic list), else return `cond-{enc}-primary`.
    """
    if chronic_condition_codes:
        idx = _matching_chronic_index(str(primary_dx_code or ""), [str(c or "") for c in chronic_condition_codes])
        if idx is not None:
            return chronic_condition_ids(patient_id, [str(c or "") for c in chronic_condition_codes])[idx]
    return encounter_primary_condition_id(patient_id, encounter_id)


def is_chronic_primary(record: dict) -> bool:
    """Return True when this encounter's primary dx merges into a chronic
    Condition. Used by `_build_conditions` to decide whether to skip the
    encounter-primary Condition emission."""
    dx = record.get("clinical_diagnosis", {}) or {}
    dx_code = dx.get("discharge_diagnosis_code") or dx.get("admission_diagnosis_code", "") or ""
    return _chronic_index_for_primary(record, str(dx_code)) is not None


def encounter_diagnosis_condition_ids(conditions: list[dict], encounter_reference: str) -> list[str]:
    """Ids of the ``encounter-diagnosis`` Conditions pointing at one Encounter,
    in emission order (Issue #3597).

    The Condition builder (``_build_conditions``) is the single source of which
    encounter-diagnosis Conditions exist; ``Encounter.diagnosis[]`` is built from
    this list so every one of them is referenced from its Encounter and the two
    sides cannot drift (secondary, complication and external-cause Conditions
    included).
    """
    ids: list[str] = []
    for cond in conditions:
        if (cond.get("encounter") or {}).get("reference") != encounter_reference:
            continue
        if any(
            coding.get("code") == "encounter-diagnosis"
            for cat in cond.get("category") or []
            for coding in cat.get("coding") or []
        ):
            ids.append(str(cond["id"]))
    return ids


def carrying_condition_ids(
    conditions: list[dict],
    carried: list[dict],
    *,
    country: str,
    patient_sex: str = "",
    encounter_reference: str = "",
    problem_codes: Sequence[str] | None = None,
) -> list[str]:
    """Ids of the emitted Conditions that carry a complication the stay does
    not give a Condition of its own (Issue #3905), in the order of
    ``clinical_diagnosis.carried_complications``.

    A carried entry names the code of the diagnosis that stands for the
    complication (principal, secondary, working or chronic). Its Condition is
    the emitted one with that code in the country's system, either of this
    encounter or on the problem list; a code with no emitted Condition adds
    nothing, so no reference dangles. ``Encounter.diagnosis[]`` lists each id
    not already there.
    """
    ids: list[str] = []
    for entry in carried:
        code = str(entry.get("carrying_code") or "")
        if not code:
            continue
        emitted = icd10_emit_code(
            system_key_for("diagnosis", country),
            map_diagnosis_code(code, country, sex=patient_sex, chronic_codes=problem_codes) or code,
        )
        for cond in conditions:
            coding = (cond.get("code") or {}).get("coding") or [{}]
            if coding[0].get("code") != emitted:
                continue
            categories = {x.get("code") for cat in cond.get("category") or [] for x in cat.get("coding") or []}
            of_encounter = (cond.get("encounter") or {}).get("reference") == encounter_reference
            if ("problem-list-item" in categories or (of_encounter and "encounter-diagnosis" in categories)) and str(
                cond["id"]
            ) not in ids:
                ids.append(str(cond["id"]))
                break
    return ids


def generalises(general: str, specific: str) -> bool:
    """True when ``general`` is the unspecified code of the family ``specific`` states more precisely.

    The bare category or ``.9`` form (``is_general_code``: E11.9 for E11.10, F32.9 for F32.2), or
    an unspecified code ending in 9 whose leading characters the other code shares (ICD-10-CM
    J45.909, unspecified asthma, for J45.901, with exacerbation). Used by ``Encounter.diagnosis``
    (Issue #4911): a generic comorbidity is not listed beside the specific code that replaces it.
    """
    if not general or general == specific or _icd_base(general) != _icd_base(specific):
        return False
    if is_general_code(specific):
        return False
    return is_general_code(general) or (general.endswith("9") and specific.startswith(general[:-1]))
