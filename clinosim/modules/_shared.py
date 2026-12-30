"""Helpers shared by the enricher modules (the modules that add one kind of data, such as allergies or
immunizations, to a finished patient record), kept here so they are not duplicated.

It belongs to the enrichers that are always on because the data they add is near-essential: without
it a record would be clinically inconsistent (AD-55).

Helpers used across multiple modules under ``clinosim/modules/<name>/enricher.py``
that would otherwise be duplicated. Add new cross-module helpers here when
DRY violations appear (and only then — premature centralization is worse than
local duplication).
"""

from __future__ import annotations

import calendar
from collections.abc import Mapping
from typing import Any

import numpy as np

from clinosim.countries import is_jp as is_jp
from clinosim.countries import is_us as is_us

# ────────────────────────────────────────────────────────────────────
# Cross-writer/reader id markers.

# STOP (discontinuation) order id marker used by daily-loop simulators
# when a treatment-modification archetype discontinues an active
# medication (see ``clinosim/simulator/inpatient.py:1147`` and
# ``sanitize_id_token``'s docstring). FHIR emitters (currently
# ``clinosim/modules/output/fhir_r4/medications/medications.py``) key on this marker
# to override MedicationRequest.status → ``"stopped"`` (Issue #436;
# investigation ruled out F1 because reassigning
# ``OrderStatus.STOPPED`` at Order creation shifts ``generate_mar``'s
# per-order rng cursor and violates AD-16 determinism). Marker
# constant is shared so writer and reader stay in lockstep — the same
# convention as ``ABX_ORDER_ID_PREFIX`` in ``modules/antibiotic/engine.py``.
MED_STOP_ORDER_ID_MARKER: str = "-STOP-"
# Issue #3864: the id marker of a medication order started for a complication
# (therapeutic anticoagulation, IV PPI) and of the stop marker of an
# anticoagulant held for a bleeding complication.
COMPLICATION_TREATMENT_ORDER_ID_MARKER: str = "-COMPTX-"
COMPLICATION_HOLD_ORDER_ID_MARKER: str = "-COMPHOLD-"

# ``VerdictRule.rule_id`` of the safety-skip entry that records a therapeutic
# anticoagulant a complication's treatment withholds (an active bleed, or an
# intracranial hemorrhage as the principal diagnosis; Issues #3960, #3972): written
# by the simulator, read by the discharge summary's hospital course.
COMPLICATION_ANTICOAGULATION_WITHHELD_RULE: str = "complication-anticoagulation-withheld"
# ``VerdictRule.rule_id`` of the discharge hold that records a drug the discharge
# step leaves off for the creatinine clearance (its label contraindicates or does
# not recommend it there; Issue #4266), logged whether or not the patient took
# it: written by the simulator (``discharge_rx``), read by the discharge
# summary's hospital course.
DISCHARGE_RENAL_WITHHOLD_RULE: str = "discharge-renal-withhold"
# ``VerdictRule.rule_id`` of the discharge hold that records the agent the protocol
# planned and the discharge prescription leaves off because the patient already
# takes another agent of the class (two DOACs; Issue #4284), logged whether or not
# the patient took the planned one: written by the simulator (``discharge_rx``),
# read by the discharge summary's hospital course.
DISCHARGE_HOME_ANTICOAGULANT_KEPT_RULE: str = "discharge-home-anticoagulant-kept"
# ``VerdictRule.rule_id`` of the discharge hold that records an anticoagulant or
# antiplatelet a bleed complication held in hospital and that the discharge
# prescription does not restart (Issue #4294): written by the simulator
# (``discharge_rx``), read by the discharge summary's hospital course and the
# discharge instructions.
DISCHARGE_BLEED_WITHHOLD_RULE: str = "discharge-bleed-withhold"
# ``VerdictRule.rule_id`` of the discharge hold that records a home drug the
# discharge prescription leaves off because the stay's final creatinine still met
# the acute kidney injury definition (Issues #3281, #4350, #4434), and the one
# for metformin while the final lactate is at or above the hold threshold
# (Issues #3539, #4434): written by the simulator (``discharge_rx._aki_hold``),
# read by the write-back that keeps the drug as a held medication
# (``simulator.helpers._note_held_medications``) and by the progress notes (a
# discharge decision, not a hold in the stay).
DISCHARGE_AKI_HOLD_RULE: str = "discharge-aki-hold"
DISCHARGE_LACTATE_HOLD_RULE: str = "discharge-lactate-hold"

# ``Order.order_set`` values (Issue #3242), shared by the writer (order
# engine) and the readers (the ED note): the order set an admission order was
# written in. ``ORDER_SET_ADMISSION_INITIAL`` is the initial workup and first
# treatment (for a via-ED admission, the ED orders);
# ``ORDER_SET_ADMISSION_CARE`` is the ward care written with the admission
# (catheter, bed rest, diet, precautions). Other orders carry ``""``.
ORDER_SET_ADMISSION_INITIAL: str = "admission_initial"
ORDER_SET_ADMISSION_CARE: str = "admission_care"

# The severity category the co-disease of a mixed admission is simulated with
# (Issue #3392): the simulator applies its ``moderate`` onset and the
# admission assessment names it, so both read this one constant.
CO_DISEASE_SEVERITY: str = "moderate"

# ``VitalSignRecord.data_source`` of the arrival set the ED triage nurse
# records for a patient admitted through the ED (Issue #3243), shared by the
# writer (the triage enricher) and the readers (FHIR routes it to the ED
# bridge Encounter).
ED_TRIAGE_DATA_SOURCE: str = "ed_triage"


def is_admitted_via_ed(encounter: Any) -> bool:
    """True when ``encounter`` is a stay admitted through the ED
    (``admit_source`` ``emd``, as the enum or its serialized string)."""
    raw = get_attr_or_key(encounter, "admit_source", "") or ""
    return str(getattr(raw, "value", raw)).lower() == "emd"


def random_day_of_month(rng: np.random.Generator, year: int, month: int) -> int:
    """A uniform day of ``month`` (1 to its last day, incl. 29 Feb in leap years).

    One ``rng.integers`` draw. Replaces the former days-1-27 draws that left
    the 28th-31st with no events (Issue #2177).
    """
    return int(rng.integers(1, calendar.monthrange(year, month)[1] + 1))


def strip_protocol_prefix(name: str) -> tuple[str, str]:
    """Strip protocol/category prefix from drug order text (AD-50).

    "DVT_prophylaxis: Enoxaparin 2000IU SC daily"
        → ("Enoxaparin 2000IU SC daily", "DVT prophylaxis")
    "antipyretic: Acetaminophen 500mg PO q6h PRN temp >= 38.5"
        → ("Acetaminophen 500mg PO q6h PRN temp >= 38.5", "antipyretic")
    "Ceftriaxone 1g IV q8h" → ("Ceftriaxone 1g IV q8h", "")

    Returns (cleaned_name, protocol_category).

    Promoted from ``modules/output/_fhir_common.py`` so that narrative rendering (``modules/document``) needs the same
    normalization as the FHIR medication builders — single edit point per the
    data-logic unification rule. ``_fhir_common.strip_protocol_prefix`` is an
    alias of this function.
    """
    if ":" in name:
        prefix, rest = name.split(":", 1)
        rest = rest.strip()
        if rest:
            return rest, prefix.replace("_", " ").strip()
    return name, ""


_ID_ALLOWED_XLATE = str.maketrans(
    {
        "_": "-",
        " ": "-",
        "/": "-",
        "\\": "-",
        ",": "",
        "(": "",
        ")": "",
        "[": "",
        "]": "",
        ":": "-",
        ";": "",
        "'": "",
        '"': "",
        "&": "and",
        "+": "-",
        "*": "",
        "?": "",
        "!": "",
    }
)


def sanitize_id_token(token: str, max_len: int = 40) -> str:
    """Normalize a free-text fragment into a FHIR R4 ``id``-safe token.

    FHIR R4 ``id`` type restricts to ``[A-Za-z0-9\\-\\.]{1,64}`` — anything
    else in a resource id fails HAPI validator with a hard error. Free-text
    fragments like ``drug_name[:8]`` / ``proc[:8]`` (used to build
    ``ORD-{enc}-STOP-D{day}-...`` order ids in the daily-loop simulators)
    leak underscores, spaces, punctuation, and non-ASCII into id strings.
    This helper is the single source of truth for producing the fragment
    that ends up inside a resource id.

    fix (iris4h-ai HAPI FB): 24 Procedure / 3 MedicationRequest /
    2 ServiceRequest ids carried ``NIV_BiPA`` / ``Broad sp`` / ``DIC_p``
    substrings from raw ``drug[:8]`` slices. Route those slices through
    ``sanitize_id_token(name)[:max_len]`` — never truncate first.

    ``max_len`` is a defensive upper bound on the *emitted* fragment (the
    caller still owns the overall id length, which must stay under 64
    characters after joining prefixes / suffixes).
    """
    if not token:
        return ""
    # translate first (may produce empty runs), then drop stray non-ASCII
    t = token.translate(_ID_ALLOWED_XLATE)
    # collapse runs of dashes / dots into single dashes; strip leading/trailing
    out_chars: list[str] = []
    prev_dash = False
    for c in t:
        if c == "-":
            if not prev_dash:
                out_chars.append(c)
                prev_dash = True
            continue
        # any leftover non-safe char → drop (defensive; xlate covers common ones)
        if c.isalnum() or c == ".":
            out_chars.append(c)
            prev_dash = False
    out = "".join(out_chars).strip("-.")
    return out[:max_len]


def is_drug_spec_in_age_band(spec: dict, patient_age: int | None) -> bool:
    """True when ``patient_age`` lies inside the drug spec's optional
    ``min_age`` / ``max_age`` bounds (inclusive); always true for an unknown
    age."""
    if patient_age is None:
        return True
    _amax = spec.get("max_age")
    _amin = spec.get("min_age")
    if _amax is not None and patient_age > int(_amax):
        return False
    if _amin is not None and patient_age < int(_amin):
        return False
    return True


def sample_with_exclusive_classes(
    drug_specs: list[dict],
    exclusive_classes: set[str] | frozenset[str],
    rng: np.random.Generator,
    *,
    independent_mode: str = "bernoulli",
    context: str = "",
    patient_age: int | None = None,
) -> list[dict]:
    """Partition drug_specs by ``drug_class`` + ``exclusive_classes``, return
    the drug_specs actually selected for prescription.

    Two selection modes coexist within one call (Issue #432 single-mechanism):

    - **Exclusive class draw**: drugs whose ``drug_class`` is in
      ``exclusive_classes`` are grouped by class, and each class does an
      independent categorical draw across its members' ``probability``
      values. At most one drug per exclusive class is selected. The
      residual mass (``1 - sum(probs)``) becomes a "no drug from this
      class" branch. Sum > 1.0 in an exclusive class is a YAML author
      error and raises ``ValueError`` (fail-loud).

    - **Non-exclusive drugs** (drugs with no ``drug_class`` or whose class
      is not in the exclusive set) are selected per ``independent_mode``:

      * ``"bernoulli"`` (default): independent Bernoulli per drug using its
        ``probability`` field (drugs with probability >= 1.0 always selected).
        Used by population-time activator where per-drug independent draws
        model "some drugs are optional".
      * ``"always"``: include unconditionally, ignoring ``probability``.
        Used by ``build_discharge_rx`` where the pre-existing legacy
        semantics are "every drug listed for this discharge_oral block is
        prescribed" (byte-compat with disease protocols that predate
        Issue #432 and rely on unconditional emit).

    This helper deliberately does NOT do renal-hold checks, drug-name
    localization (``drug_ja``), item construction, or ``seen`` dedup — those
    differ between callers (activator vs discharge_rx builder) and stay in
    the call sites so the helper stays testable and semantically small.

    Args:
        drug_specs: list of drug spec dicts, each optionally carrying
            ``drug_class: str`` and/or ``probability: float`` fields.
        exclusive_classes: set/frozenset of drug_class labels that must be
            selected mutually exclusively. Empty set = no exclusive draw
            (all drugs go through the independent path).
        rng: seeded numpy Generator (AD-16 determinism).
        independent_mode: ``"bernoulli"`` (default) or ``"always"``.
        context: optional human-readable label included in the fail-loud
            ``ValueError`` message when an exclusive class has probability
            sum > 1.0 (e.g. ``"ICD I48"`` or ``"disease pulmonary_embolism
            discharge_oral"``).

    Returns:
        list of drug_spec dicts (subset of the input, preserving input dict
        identity — no copies). Order: exclusive-class picks first (in the
        order classes were first seen), then non-exclusive picks (in input
        order).

    Raises:
        ValueError: if any exclusive class has ``sum(probabilities) > 1.0``.
    """
    by_exclusive_class: dict[str, list[dict]] = {}
    independent: list[dict] = []
    for spec in drug_specs:
        if not isinstance(spec, dict):
            continue
        # Issue #1325: age-gated prescribing preferences (AGS Beers 2023
        # "avoid" list — Paroxetine for age ≥ 65, potential future
        # Diphenhydramine / Diazepam entries). Drugs may declare
        # ``max_age`` (upper bound, inclusive) and/or ``min_age`` (lower
        # bound, inclusive); patients outside the accepted band drop the
        # entry silently. Filtering happens BEFORE the categorical /
        # Bernoulli split so an exclusive-class residual mass reflects
        # the actual accepted subset for the patient. The
        # exclusive-class draw still consumes one ``rng.choice`` per
        # class regardless of member count, and non-exclusive drugs are
        # filtered before their Bernoulli loop (see docs). Silent skip
        # is intentional; the emit is a data-quality preference, not a
        # hard contraindication (call the drug-safety module for those).
        if not is_drug_spec_in_age_band(spec, patient_age):
            continue
        cls = spec.get("drug_class")
        if cls and cls in exclusive_classes:
            by_exclusive_class.setdefault(cls, []).append(spec)
        else:
            independent.append(spec)

    selected: list[dict] = []

    # Exclusive-class categorical draws.
    for cls, drugs in by_exclusive_class.items():
        probs = [float(d.get("probability", 1.0)) for d in drugs]
        total = sum(probs)
        if total > 1.0 + 1e-9:
            label = f" ({context})" if context else ""
            raise ValueError(
                f"sample_with_exclusive_classes: exclusive_class {cls!r} "
                f"probability sum={total:.3f} > 1.0{label} — invalid categorical distribution"
            )
        weights = probs + [max(0.0, 1.0 - total)]
        idx = int(rng.choice(len(weights), p=weights))
        if idx == len(drugs):
            continue  # residual: no drug from this class
        selected.append(drugs[idx])

    # Non-exclusive drugs.
    if independent_mode == "always":
        selected.extend(independent)
    elif independent_mode == "bernoulli":
        for spec in independent:
            prob = float(spec.get("probability", 1.0))
            if prob < 1.0 and rng.random() >= prob:
                continue
            selected.append(spec)
    else:
        raise ValueError(
            f"sample_with_exclusive_classes: independent_mode must be 'bernoulli' or 'always', got {independent_mode!r}"
        )

    return selected


def practitioner_name(staff_id: str, roster_map: dict[str, dict] | None) -> str:
    """The roster name of staff ``staff_id``, or ``""`` when the id is not in
    the roster — never the raw id and never a fabricated name. The one
    practitioner-name resolver for FHIR reference displays and narrative text
    (Issue #2270)."""
    staff = (roster_map or {}).get(staff_id) if staff_id else None
    return str((staff or {}).get("name", "") or "").strip()


def select_allied_staff_id(pool: list[str], role: str, encounter_id: str) -> str:
    """The allied-health staff id of ``role`` assigned to ``encounter_id``,
    or ``""`` when ``pool`` is empty.

    Deterministic and RNG-free: the index is the character-code sum of
    ``"<role>:<encounter_id>"`` modulo the sorted pool size, so every record
    that names the encounter's therapist (the CareTeam participant and the
    rehabilitation sessions, Issue #3319) resolves to the same person. The
    role salt keeps different roles from co-varying on one encounter.
    """
    ids = sorted(pool)
    if not ids:
        return ""
    return ids[sum(ord(c) for c in f"{role}:{encounter_id}") % len(ids)]


def get_attr_or_key(obj: Any, name: str, default: Any = None) -> Any:
    """Read ``name`` from ``obj`` whether ``obj`` is a mapping or has attributes.

    Used by enrichers that consume ``ctx`` / ``ctx.config`` / record objects
    that may arrive as either dataclass instances or dicts depending on
    upstream loaders. Returns ``default`` if the attribute / key is missing
    or if ``obj`` is ``None``.
    """
    if obj is None:
        return default
    # Plain dicts first: the abstract Mapping check is several times slower
    # and this reader runs millions of times in a narrative pass.
    if type(obj) is dict:
        return obj.get(name, default)
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def set_attr_or_key(obj: Any, name: str, value: Any) -> None:
    """Set ``name`` on ``obj`` whether ``obj`` is a dict or a dataclass instance.

    Write-side counterpart to ``get_attr_or_key``. Replaces the
    ``if isinstance(rec, dict): rec["x"] = value else: rec.x = value``
    branching pattern scattered across enrichers (dual-access sweep, 2026-07-02
    grand design review). For a single top-level field replacement only — for
    nested containers (e.g. a record's ``extensions`` dict) or list
    append/extend, use ``get_or_create_container`` and mutate the returned
    container directly.
    """
    if isinstance(obj, dict):
        obj[name] = value
    else:
        setattr(obj, name, value)


def get_or_create_container(obj: Any, name: str, factory: type) -> Any:
    """Get the mutable dict/list field ``name`` off ``obj``, creating it via
    ``factory()`` if ``obj`` is a dict and the key is missing.

    Dataclass instances always have the field already (via
    ``field(default_factory=...)``), so no creation is needed on that path —
    only ``getattr`` is used. The returned container is a plain dict/list
    either way, so callers mutate it directly (``container["k"] = v``,
    ``container.append(item)``, ``container.extend(items)``) without further
    isinstance branching. Composes for nested containers: call again on the
    dict this function just returned to reach a second level (e.g.
    ``extensions`` then a key inside it).
    """
    if isinstance(obj, dict):
        return obj.setdefault(name, factory())
    return getattr(obj, name)


def normalize_probabilities(
    probs: list[float] | np.ndarray,
    fallback: str = "uniform",
) -> np.ndarray:
    """Normalize a non-negative weight vector to sum to 1.0.

    Args:
        probs: array or list of non-negative weights.
        fallback: "uniform" (default) returns equal weight on non-positive sum;
            "raise" raises ValueError instead.

    Conventions:

    - **YAML-sourced callsites MUST use ``fallback="raise"``** so a YAML edit
      accident (e.g. all weights set to 0) is caught loudly at runtime instead
      of silently defaulting to uniform sampling.
      All 15 YAML-sourced callsites have been migrated as of 2026-06-27
      (10 of them in hai / population / clinical_course and 5 in
      code_status / family_history / care_level / observation/microbiology).
    - **Inline literal weight callsites MAY use ``fallback="uniform"``** (the
      default), since literal weight lists cannot zero out via YAML editing.
    - Upstream validators (``MicrobiologyConfig``,
      ``HaiOrganisms``, ``_validate_demographics``,
      ``_validate_names``, ``_validate_addresses``) catch zero-sum at import
      time as an additional layer of defense (silent-no-op defense triplet:
      canonical constants + upstream validate + backward raise).

    Returns:
        np.ndarray of dtype float64 summing to 1.0.

    Byte-clean migration property: for the typical pre-A3 pattern
    ``arr = np.asarray(probs, dtype=float); arr / arr.sum()`` (numpy
    float64 sum) this helper produces a byte-identical output, because
    ``float(np.float64)`` is bit-preserving for finite values, so the
    divisor bit pattern matches and the resulting float64 array matches.

    NOTE: this is NOT pure idempotency. An input that sums to ``0.9999...``
    in float64 (e.g. ``[0.27, 0.18, 0.16, 0.13, 0.10, 0.06, 0.10]``) is
    NOT returned unchanged; it is divided by ``0.9999...`` and gets a small
    perturbation (~1e-17 per element). The byte-clean property is symmetry
    with the pre-existing code, not identity on already-normalized arrays.

    Raises:
        ValueError: if the input is empty, if any weight is negative, or if the
            input sums to zero and ``fallback="raise"``.
    """
    arr = np.asarray(probs, dtype=float)
    if len(arr) == 0:
        raise ValueError("normalize_probabilities: empty weight vector; cannot normalize")
    if (arr < 0).any():
        raise ValueError(f"normalize_probabilities: negative weight in {list(arr)}")
    total = float(arr.sum())
    if total <= 0:
        if fallback == "uniform":
            n = max(len(arr), 1)
            return np.ones(n) / n
        raise ValueError(f"normalize_probabilities: non-positive sum in {list(arr)}")
    return arr / total
