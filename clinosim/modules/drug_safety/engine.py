"""drug_safety engine — check_pair, check_candidate_against_active, suggest_alternative.

The disease_ctx branch of suggest_alternative reads disease-YAML
alternatives via ``disease.protocol.alternatives_by_indication``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from clinosim.datafiles import load_validated_yaml
from clinosim.fired_counters import count
from clinosim.locale.localized import language_slot
from clinosim.locale.snomed_policy import snomed_text
from clinosim.modules.drug_safety._models import (
    AllergyContraindicationsFile,
    ContraindicationsFile,
    DiseaseContraindicationsFile,
    DrugSubstitutionFile,
    PregnancyContraindicationsFile,
)
from clinosim.modules.drug_safety.classifier import (
    canonical_name,
    japanese_display,
    resolve_classes,
)
from clinosim.modules.drug_safety.verdict import (
    SEVERITY_RANK,
    SafetySkipEntry,
    SafetyVerdict,
    Severity,
)
from clinosim.modules.order.stop_marker import is_stop_marker

_HERE = Path(__file__).resolve().parent
_CONTRAINDICATIONS_YAML = _HERE / "reference_data" / "contraindications.yaml"
_DISEASE_CONTRAINDICATIONS_YAML = _HERE / "reference_data" / "disease_contraindications.yaml"
_SHARED_SUBSTITUTION_YAML = _HERE / "reference_data" / "drug_substitution.yaml"
_ALLERGY_CONTRAINDICATIONS_YAML = _HERE / "reference_data" / "allergy_contraindications.yaml"
_PREGNANCY_CONTRAINDICATIONS_YAML = _HERE / "reference_data" / "pregnancy_contraindications.yaml"


@dataclass(frozen=True)
class AlternativeDrug:
    """A safer substitute drug proposed by the drug-safety gate: English and Japanese names, default
    dose, route and frequency, and the YAML entry it came from.
    """

    drug: str
    drug_ja: str
    default_dose: str
    default_route: str
    default_frequency: str
    # yaml provenance, e.g. "modules/drug_safety/reference_data/drug_substitution.yaml#pain_management[0]"
    source_path: str


_ALLOWED = SafetyVerdict(
    severity="allowed",
    rule_id=None,
    matched_classes=None,
    matched_active_drug=None,
    rationale_en=None,
    rationale_ja=None,
    substitution_hint=None,
)


@lru_cache(maxsize=1)
def _load_contraindications() -> dict[str, Any]:
    """``contraindications.yaml``, validated by ``ContraindicationsFile``."""
    return load_validated_yaml(_CONTRAINDICATIONS_YAML, ContraindicationsFile)


@lru_cache(maxsize=1)
def discharge_reconciliation_rules() -> frozenset[str]:
    """Rule ids the discharge prescription reconciles (Issue #2713)."""
    return frozenset(str(r) for r in _load_contraindications().get("discharge_reconciliation_rules") or [])


@lru_cache(maxsize=1)
def rule_keeps() -> dict[str, str]:
    """``{rule id: class kept}`` of the rules that name the side every path keeps when the pair
    meets (``keeps``, Issue #4249); the drug of the other side is the one that leaves."""
    return {str(r["id"]): str(r["keeps"]) for r in _load_rules() if r.get("keeps")}


@lru_cache(maxsize=1)
def discharge_reconciliation_keeps() -> dict[str, str]:
    """``{rule id: class kept}`` of the reconciled rules whose sides differ (Issue #3923): the
    reconciled rules' :func:`rule_keeps` (Issue #4249)."""
    reconciled = discharge_reconciliation_rules()
    return {rule_id: kept for rule_id, kept in rule_keeps().items() if rule_id in reconciled}


@lru_cache(maxsize=1)
def _yield_stops() -> dict[str, dict[str, str]]:
    """``{rule id: {"intent": ..., "reason": ...}}`` of the rules with a ``yield_stop``."""
    return {str(r["id"]): dict(r["yield_stop"]) for r in _load_rules() if r.get("yield_stop")}


def drugs_yielding_to(candidate: str, active_meds: Sequence[str]) -> list[tuple[str, SafetyVerdict]]:
    """The drugs of ``active_meds`` that leave when ``candidate`` is started during the stay
    (Issue #4249): each one a rule rules out beside the candidate (``default_action`` skip) and
    whose kept side (``keeps``) is a class of the candidate, as ``(active name as given, verdict)``.
    A stop marker is not a running drug and gives none; the order of ``active_meds`` is kept.
    Draws nothing."""
    if not candidate or is_stop_marker(candidate):
        return []
    classes = set(resolve_classes(candidate))
    keeps = rule_keeps()
    out: list[tuple[str, SafetyVerdict]] = []
    for active in active_meds:
        for verdict in check_candidate_against_active(candidate, [active]):
            if verdict.default_action == "skip" and keeps.get(str(verdict.rule_id)) in classes:
                out.append((active, verdict))
                break
    return out


def yield_stop_intent(rule_id: str) -> str:
    """The ``order_intent`` phrase key of the stop marker of a drug that leaves under ``rule_id``
    (the rule's ``yield_stop.intent``; ``{day}``, ``{drug}`` the started drug)."""
    return _yield_stops()[rule_id]["intent"]


def yield_stop_entry(
    verdict: SafetyVerdict,
    *,
    encounter_id: str,
    stopped: str,
    kept: str,
    at: datetime,
    hospital_day: int,
) -> SafetySkipEntry:
    """The safety-skip entry that states the stop of ``stopped`` because ``kept`` was started
    (Issue #4249): a ``switch`` ("X was discontinued on day N (reason)") dated ``at`` and the
    1-based ``hospital_day``, its reason the ``safety_text`` phrase of the rule's
    ``yield_stop.reason`` with the started drug's name in each language. Draws nothing."""
    from clinosim.locale.i18n import t

    reason_key = _yield_stops()[str(verdict.rule_id)]["reason"]
    kept_en = canonical_name(kept) or kept
    reason_en = t(f"safety_text.{reason_key}", "en", drug=kept_en)
    reason_ja = t(f"safety_text.{reason_key}", "ja", drug=japanese_display(kept) or kept_en)
    return SafetySkipEntry(
        encounter_id=encounter_id,
        candidate_drug=canonical_name(stopped) or stopped,
        candidate_drug_ja=japanese_display(stopped) or stopped,
        active_conflict=reason_en,
        active_conflict_ja=reason_ja,
        verdict=SafetyVerdict(
            severity=verdict.severity,
            rule_id=verdict.rule_id,
            matched_classes=verdict.matched_classes,
            matched_active_drug=kept_en,
            rationale_en=reason_en,
            rationale_ja=reason_ja,
            substitution_hint=None,
        ),
        substituted_with=None,
        substituted_with_ja=None,
        context_hint=reason_en,
        timestamp=at.isoformat(),
        event_type="switch",
        stopped_on_day=hospital_day,
    )


def reconciliation_keeps_candidate(verdict: SafetyVerdict, candidate: str) -> bool:
    """True when ``verdict`` is a reconciled rule whose kept class (``discharge_reconciliation_keeps``)
    is the ``candidate``'s: the candidate stays and the active drug it conflicts with is the one dropped."""
    kept = discharge_reconciliation_keeps().get(str(verdict.rule_id))
    return kept is not None and kept in resolve_classes(candidate)


@lru_cache(maxsize=1)
def discharge_reconciliation_keeps_taken() -> frozenset[str]:
    """Rule ids of the reconciled rules whose discharge reconciliation keeps the agent the patient
    takes over the one only the protocol plans (``discharge_reconciliation_keeps_taken``, Issue
    #4284: two DOACs)."""
    return frozenset(str(r) for r in _load_contraindications().get("discharge_reconciliation_keeps_taken") or [])


def reconciliation_keeps_taken(verdict: SafetyVerdict) -> bool:
    """True when ``verdict`` is a reconciled rule that keeps the agent the patient takes
    (:func:`discharge_reconciliation_keeps_taken`); the caller tells which drug that is."""
    return str(verdict.rule_id) in discharge_reconciliation_keeps_taken()


def reconciliation_drops_candidate(verdict: SafetyVerdict, candidate: str) -> bool:
    """True when ``verdict`` is a reconciled rule (Issue #2713) the ``candidate`` loses: a second agent of
    the same class, or (Issue #3923) the side of the rule that is not its kept class."""
    return verdict.rule_id in discharge_reconciliation_rules() and not reconciliation_keeps_candidate(
        verdict, candidate
    )


def triple_therapy_after_acs_plan() -> dict[str, Any]:
    """The antithrombotic plan for a patient on an anticoagulant who leaves on
    DAPT after ACS (``contraindications.yaml`` ``triple_therapy_after_acs``)."""
    return dict(_load_contraindications()["triple_therapy_after_acs"])


def acs_plan_p2y12_names() -> dict[str, str]:
    """``{"en": ..., "ja": ...}`` catalog names of the P2Y12 inhibitor the ACS
    plan gives with an oral anticoagulant (``p2y12_with_oac``). The one source
    of that drug for the in-stay gate and the discharge prescription."""
    from clinosim.codes.drugs import resolve_drug

    return dict(resolve_drug(str(triple_therapy_after_acs_plan()["p2y12_with_oac"])).names)


def acs_plan_action(candidate: str, verdicts: Sequence[SafetyVerdict]) -> str | None:
    """What the ACS antithrombotic plan does with an in-stay ``candidate``
    order whose ``verdicts`` block it (Issue #3234).

    Returns ``None`` when the plan does not apply: nothing blocks the
    candidate, or a blocking verdict comes from a rule outside the plan's
    ``replaces_rules`` (a duplicate P2Y12 inhibitor, an allergy, a disease
    rule). Otherwise ``"switch"`` for a P2Y12 inhibitor other than the plan's
    (given as the plan's agent instead) and ``"keep"`` for aspirin or the
    plan's own P2Y12 inhibitor (given, with the plan's caution).
    """
    blocking = [v for v in verdicts if v.default_action == "skip"]
    replaces = set(triple_therapy_after_acs_plan()["replaces_rules"])
    if not blocking or any(v.rule_id not in replaces for v in blocking):
        return None
    if "antiplatelet.p2y12" in resolve_classes(candidate) and canonical_name(candidate) != acs_plan_p2y12_names().get(
        "en"
    ):
        return "switch"
    return "keep"


def acs_plan_verdict(base: SafetyVerdict, *, keep: bool) -> SafetyVerdict:
    """``base`` (an anticoagulant + antiplatelet verdict) restated with the ACS
    plan's rationale; for an order the plan keeps, at severity ``moderate``
    (given with a note)."""
    plan = triple_therapy_after_acs_plan()
    return SafetyVerdict(
        severity="moderate" if keep else base.severity,
        rule_id=base.rule_id,
        matched_classes=base.matched_classes,
        matched_active_drug=base.matched_active_drug,
        rationale_en=language_slot(plan.get("rationale"), "en") or None,
        rationale_ja=language_slot(plan.get("rationale"), "ja") or None,
        substitution_hint=None,
    )


def acs_plan_p2y12_alternative() -> AlternativeDrug:
    """The in-stay order of the plan's P2Y12 inhibitor (``p2y12_order_*``)."""
    plan = triple_therapy_after_acs_plan()
    names = acs_plan_p2y12_names()
    return AlternativeDrug(
        drug=names.get("en", ""),
        drug_ja=names.get("ja", "") or names.get("en", ""),
        default_dose=str(plan["p2y12_order_dose"]),
        default_route="PO",
        default_frequency=str(plan["p2y12_order_frequency"]),
        source_path="modules/drug_safety/reference_data/contraindications.yaml#triple_therapy_after_acs",
    )


def limit_triple_antithrombotic(items: list[dict], home_medications: list[str]) -> None:
    """Issue #2717: with an oral anticoagulant (on this prescription or at
    home), dual antiplatelet therapy becomes the anticoagulant + clopidogrel,
    and aspirin a short course (not carried into the home medications).
    Issue #3234: the in-stay gate of an ACS admission applies the same plan
    (``drug_safety.acs_plan_action``)."""

    def classes(name: str) -> set[str]:
        return set(resolve_classes(name) or ())

    names = [str(i.get("drug_name", "") or "") for i in items]
    on_oac = any({"anticoagulant.doac", "anticoagulant.vka"} & classes(n) for n in [*names, *home_medications] if n)
    p2y12 = [i for i in items if "antiplatelet.p2y12" in classes(str(i.get("drug_name", "")))]
    aspirin = [i for i in items if "antiplatelet.cox_inhibitor" in classes(str(i.get("drug_name", "")))]
    if not (on_oac and p2y12 and aspirin):
        return
    count("drug_safety.triple_antithrombotic.limited")
    plan = triple_therapy_after_acs_plan()
    keep = acs_plan_p2y12_names()
    for item in p2y12:
        if item["drug_name"] != keep.get("en"):
            item["drug_name"] = keep.get("en", item["drug_name"])
            item["drug_name_ja"] = keep.get("ja", item.get("drug_name_ja", ""))
            item["dose"] = str(plan.get("p2y12_dose", item.get("dose", "")))
    for item in aspirin:
        item["duration_days"] = int(plan.get("aspirin_days", 7))


def aspirin_beside_doac(name: str, taken: list[str], home: list[str] | None = None) -> SafetyVerdict | None:
    """Issue #4765: the ``doac-plus-aspirin`` verdict of ``name`` beside a DOAC in
    ``taken`` (a prescription, or the drugs a person takes), None when ``name``
    is not an aspirin that meets one there, or when a P2Y12 inhibitor is in
    ``taken`` or ``home``: the pair then belongs to the antithrombotic plan
    after ACS or PCI (``limit_triple_antithrombotic``). The discharge
    prescription and the yearly home medications read it; each decides which
    aspirin it applies to."""
    if any("antiplatelet.p2y12" in resolve_classes(n) for n in [name, *taken, *(home or [])] if n):
        return None
    for other in taken:
        if not other or "anticoagulant.doac" not in resolve_classes(other):
            continue
        verdict = check_pair(name, other)
        if verdict.rule_id == "doac-plus-aspirin":
            return verdict
    return None


@lru_cache(maxsize=1)
def _load_rules() -> list[dict[str, Any]]:
    return list(_load_contraindications().get("rules", []))


def _is_exempt(rule: dict[str, Any], lhs_side: set[str], rhs_side: set[str]) -> bool:
    """True when the drug pair is one the rule's ``exempt`` list excludes
    (Issue #3003: heparin with antiplatelet aspirin)."""
    return any(ex["lhs"] in lhs_side and ex["rhs"] in rhs_side for ex in rule.get("exempt") or ())


def _match_rule(classes_a: list[str], classes_b: list[str]) -> SafetyVerdict:
    """Return the highest-severity SafetyVerdict for (classes_a, classes_b)."""
    set_a = set(classes_a)
    set_b = set(classes_b)
    best: SafetyVerdict = _ALLOWED
    best_rank = -1
    for rule in _load_rules():
        lhs = rule["lhs"]
        rhs = rule["rhs"]
        hit_forward = lhs in set_a and rhs in set_b and not _is_exempt(rule, set_a, set_b)
        hit_reverse = lhs in set_b and rhs in set_a and not _is_exempt(rule, set_b, set_a)
        if not (hit_forward or hit_reverse):
            continue
        severity: Severity = rule["severity"]
        rank = SEVERITY_RANK[severity]
        if rank <= best_rank:
            continue
        matched = (lhs, rhs) if hit_forward else (rhs, lhs)
        best = SafetyVerdict(
            severity=severity,
            rule_id=rule["id"],
            matched_classes=matched,
            matched_active_drug=None,
            rationale_en=language_slot(rule.get("rationale"), "en") or None,
            rationale_ja=language_slot(rule.get("rationale"), "ja") or None,
            substitution_hint=rule.get("substitution_hint"),
        )
        best_rank = rank
    return best


def check_pair(drug_a: str, drug_b: str) -> SafetyVerdict:
    """Check two drugs against the interaction rules by their drug classes. Returns the safety verdict
    of the matching rule, or "allowed" when either drug has no known class or no rule matches.
    """
    classes_a = resolve_classes(drug_a)
    classes_b = resolve_classes(drug_b)
    if not classes_a or not classes_b:
        return _ALLOWED
    return _match_rule(classes_a, classes_b)


def check_candidate_against_active(
    candidate: str,
    active_meds: Sequence[str],
    *,
    same_drug_reorder: bool = False,
) -> list[SafetyVerdict]:
    """Return list of non-allowed verdicts (empty = safe to add).

    Each verdict carries ``matched_active_drug`` populated with the canonical
    name of the active med that triggered it.

    ``same_drug_reorder`` (Issue #3283): an active med that is the
    candidate's own drug is not checked against it — a new order of a drug
    the patient is already given is a dose or rate change of that drug, not
    an interaction (the in-stay order gate; ``modules/order/supersede.py``
    then stops the earlier order). Off by default: reconciliation (a
    duplicate home statin) and prophylaxis (no prophylactic heparin beside a
    heparin infusion) rely on the class rules catching the same drug twice.
    Interaction rules between different drugs of a class (heparin and
    enoxaparin) fire either way.
    """
    if is_stop_marker(candidate):
        count("stop_marker.check_candidate_against_active.candidate_marker")
        return []  # a stop marker gives no drug: nothing to check it against
    own = canonical_name(candidate) if same_drug_reorder else None
    out: list[SafetyVerdict] = []
    for active in active_meds:
        if is_stop_marker(active):
            count("stop_marker.check_candidate_against_active.active_marker")
            continue  # Issue #3960: a stopped drug's marker names it, but it is not active
        if own is not None and canonical_name(active) == own:
            continue
        v = check_pair(candidate, active)
        if v.is_allowed:
            continue
        active_canonical = canonical_name(active) or active
        out.append(
            SafetyVerdict(
                severity=v.severity,
                rule_id=v.rule_id,
                matched_classes=v.matched_classes,
                matched_active_drug=active_canonical,
                rationale_en=v.rationale_en,
                rationale_ja=v.rationale_ja,
                substitution_hint=v.substitution_hint,
            )
        )
    return out


# ---------------------------------------------------------------------------
# Disease-state contraindication check (Issue #1392 Cluster A — #1350 / #1335)
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _load_disease_rules() -> list[dict[str, Any]]:
    """Load disease-vs-drug-class rules from ``disease_contraindications.yaml``.

    Cached — the YAML never changes at runtime; a test that needs to
    reload should clear this cache directly."""
    data = load_validated_yaml(_DISEASE_CONTRAINDICATIONS_YAML, DiseaseContraindicationsFile)
    return list(data.get("rules", []))


def _condition_matches_predicate(condition_entry: Any, predicate: dict[str, Any]) -> bool:
    """Match one condition entry against a ``disease_predicate`` block.

    ``condition_entry`` is either a bare ICD code string (``"I50.32"``,
    the pre-#1769 shape) or a ``(code, stage)`` tuple carrying the
    chronic condition's staged severity (``("N18", "CKD G3b")``). The
    predicate supports:

    * ``icd_prefix`` (list of strings) — ANY entry's ``code`` begins
      with ANY listed prefix. Required.
    * ``stage_in`` (list of strings, Issue #1769) — when present, the
      entry MUST carry a stage AND the stage MUST appear in the list.
      A bare-string entry (no stage) FAILS the predicate — fail-closed
      is correct: a caller that lost stage context should not get a
      stage-contingent rule to fire by accident.

    Rules without ``stage_in`` keep the pre-#1769 code-only semantics
    for both bare-string and tuple entries (tuple entry falls through
    to code match). Extend here for future predicate kinds
    (``sex``, ``min_age``, chronic-condition flags, etc.).
    """
    prefixes = predicate.get("icd_prefix") or []
    if isinstance(condition_entry, tuple):
        code = condition_entry[0] if condition_entry else ""
        stage = condition_entry[1] if len(condition_entry) >= 2 else ""
    else:
        code = condition_entry or ""
        stage = ""
    if not code:
        return False
    if not any(str(code).startswith(str(p)) for p in prefixes):
        return False
    stage_in = predicate.get("stage_in")
    if stage_in:
        return bool(stage) and str(stage) in {str(s) for s in stage_in}
    return True


def condition_entries(conditions: Sequence[Any]) -> list[tuple[str, str]]:
    """``(code, stage)`` entries of chronic conditions for
    :func:`check_candidate_against_disease_state` — the code as stored
    (base form such as ``N18``) and the staged severity (``"CKD G4"``) or
    ``""``. Conditions without a code are left out."""
    return [
        (str(cond.code), str(getattr(cond, "stage", "") or "")) for cond in conditions if getattr(cond, "code", None)
    ]


def check_candidate_against_disease_state(
    candidate: str,
    active_conditions: Sequence[Any],
) -> list[SafetyVerdict]:
    """Return the list of non-allowed drug-vs-disease-state verdicts.

    ``candidate`` is a drug name (canonical or alias). Its expanded
    class list (``resolve_classes``) is intersected against each rule's
    ``drug_class`` filter; matching rules then check whether any
    ``active_conditions`` entry meets the rule's ``disease_predicate``.
    Every triggered rule appears as a :class:`SafetyVerdict` in the
    returned list — callers pick the highest-severity entry to drive
    skip / warn.

    Each entry in ``active_conditions`` is either a bare ICD code
    (``"I50"``, ``"N18.4"``) OR a ``(code, stage)`` tuple carrying the
    patient's staged chronic severity. Rules with a ``stage_in``
    predicate (Issue #1769) only fire when a tuple entry's stage falls
    in the listed set; rules without ``stage_in`` keep the pre-#1769
    code-prefix semantics for both shapes.

    Empty return value = no drug-vs-disease-state rule triggered; the
    candidate may still hit a drug-vs-drug rule via
    :func:`check_candidate_against_active`.

    Kept as a peer function of ``check_candidate_against_active`` — a
    caller normally invokes both and combines verdicts.
    """
    classes = resolve_classes(candidate)
    if not classes:
        return []
    class_set = set(classes)
    out: list[SafetyVerdict] = []
    for rule in _load_disease_rules():
        rule_class = str(rule.get("drug_class") or "")
        if rule_class and rule_class not in class_set:
            continue
        if class_set & set(rule.get("exclude_classes") or ()):
            continue
        predicate = rule.get("disease_predicate") or {}
        matched_entry = next(
            (entry for entry in active_conditions if _condition_matches_predicate(entry, predicate)),
            None,
        )
        if matched_entry is None:
            continue
        # Record the code portion for backward-compat parity with the
        # pre-#1769 ``matched_classes`` tuple format (callers see the
        # ICD code, not the stage).
        matched_code = matched_entry[0] if isinstance(matched_entry, tuple) else matched_entry
        severity: Severity = rule.get("severity", "moderate")
        out.append(
            SafetyVerdict(
                severity=severity,
                rule_id=rule.get("id"),
                matched_classes=(rule_class, str(matched_code)),
                matched_active_drug=None,
                rationale_en=language_slot(rule.get("rationale"), "en") or None,
                rationale_ja=language_slot(rule.get("rationale"), "ja") or None,
                substitution_hint=rule.get("substitution_hint"),
            )
        )
    return out


# ---------------------------------------------------------------------------
# Recorded-allergy check (Issue #2924)
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _load_allergy_rules() -> list[dict[str, Any]]:
    """Drug-class × allergen rules of ``allergy_contraindications.yaml``."""
    data = load_validated_yaml(_ALLERGY_CONTRAINDICATIONS_YAML, AllergyContraindicationsFile)
    return list(data.get("rules", []))


@lru_cache(maxsize=1)
def _allergy_rule_ids() -> frozenset[str]:
    return frozenset(str(r["id"]) for r in _load_allergy_rules())


def rule_kind(rule_id: str | None) -> str | None:
    """What kind of rule ``rule_id`` (a ``SafetyVerdict.rule_id``) is:
    ``"allergy"`` (drug x recorded allergy), ``"pregnancy"`` (drug x pregnancy),
    ``"disease"`` (drug x disease
    state), ``"interaction"`` (drug x drug), or None for any other id (a
    protocol hold, a demographic gate, ...). Issue #2930: the narrative words
    an allergy skip as an allergy, not as a co-administration conflict."""
    if not rule_id:
        return None
    if rule_id in _allergy_rule_ids():
        return "allergy"
    if rule_id in _disease_rule_ids():
        return "disease"
    if rule_id in _pair_rule_ids():
        return "interaction"
    if rule_id in _pregnancy_rule_ids():
        return "pregnancy"
    return None


@lru_cache(maxsize=1)
def _disease_rule_ids() -> frozenset[str]:
    return frozenset(str(r["id"]) for r in _load_disease_rules() if r.get("id"))


@lru_cache(maxsize=1)
def _disease_rule_conditions() -> dict[str, tuple[str, str]]:
    """Rule id -> (English, Japanese) name of the condition a drug-condition
    rule is about (``disease_contraindications.yaml`` ``condition``)."""
    return {str(r["id"]): (str(r["condition"]["en"]), str(r["condition"]["ja"])) for r in _load_disease_rules()}


@lru_cache(maxsize=1)
def _pair_rule_ids() -> frozenset[str]:
    return frozenset(str(r["id"]) for r in _load_rules() if r.get("id"))


def allergy_entries(allergies: Sequence[Any]) -> list[str]:
    """Allergen codes of the patient's active allergy records for
    :func:`check_candidate_against_allergies`: clinical status ``active``,
    not refuted, not the "No known allergy" assertion."""
    out: list[str] = []
    for allergy in allergies or ():
        if getattr(allergy, "is_nka", False):
            continue
        if str(getattr(allergy, "clinical_status", "active") or "active") != "active":
            continue
        if str(getattr(allergy, "verification_status", "") or "") in {"refuted", "entered-in-error"}:
            continue
        code = str(getattr(allergy, "allergen_code", "") or "")
        if code and code not in out:
            out.append(code)
    return out


def check_candidate_against_allergies(candidate: str, allergen_codes: Sequence[str]) -> list[SafetyVerdict]:
    """Non-allowed verdicts of ``candidate`` against the patient's active
    allergen codes (:func:`allergy_entries`). A rule fires when its
    ``allergen_code`` is recorded and the candidate belongs to one of its
    ``drug_classes`` and to none of its ``exclude_classes``.
    ``matched_classes`` is ``(drug class, allergen code)``."""
    if not allergen_codes:
        return []
    classes = set(resolve_classes(candidate))
    if not classes:
        return []
    codes = set(allergen_codes)
    out: list[SafetyVerdict] = []
    for rule in _load_allergy_rules():
        if str(rule["allergen_code"]) not in codes:
            continue
        if classes & set(rule.get("exclude_classes") or ()):
            continue
        matched = next((c for c in rule["drug_classes"] if c in classes), None)
        if matched is None:
            continue
        severity: Severity = rule["severity"]
        out.append(
            SafetyVerdict(
                severity=severity,
                rule_id=rule["id"],
                matched_classes=(str(matched), str(rule["allergen_code"])),
                matched_active_drug=None,
                rationale_en=language_slot(rule.get("rationale"), "en") or None,
                rationale_ja=language_slot(rule.get("rationale"), "ja") or None,
                substitution_hint=rule.get("substitution_hint"),
            )
        )
    return out


def conflict_display(verdict: SafetyVerdict) -> tuple[str, str]:
    """(English, Japanese) text of what ``verdict`` conflicts with, for a
    ``SafetySkipEntry``: the recorded allergy of an allergy rule ("Penicillin
    allergy"), the condition of a drug-condition rule ("heart failure",
    Issue #3283), otherwise the active drug that triggered it."""
    condition = _disease_rule_conditions().get(verdict.rule_id or "")
    if condition is not None:
        return condition
    if verdict.rule_id in _pregnancy_rule_ids():
        from clinosim.locale.i18n import t

        return t("safety_text.active_pregnancy", "en"), t("safety_text.active_pregnancy", "ja")
    if verdict.rule_id in _allergy_rule_ids() and verdict.matched_classes:
        from clinosim.locale.i18n import t

        code = verdict.matched_classes[1]
        en = t("safety_text.allergy_conflict", "en", allergen=snomed_text(code, "en"))
        ja = t("safety_text.allergy_conflict", "ja", allergen=snomed_text(code, "ja"))
        return en, ja
    active = verdict.matched_active_drug or ""
    return active, (japanese_display(active) or active)


def allergy_skip_verdict(candidate: str, allergies: Sequence[Any]) -> SafetyVerdict | None:
    """The highest-severity allergy verdict that drops ``candidate`` for a
    patient with ``allergies`` (allergy records), or None when it may be
    given (a caution-level verdict does not drop it)."""
    verdicts = check_candidate_against_allergies(candidate, allergy_entries(allergies))
    worst = max(verdicts, key=lambda v: SEVERITY_RANK[v.severity], default=None)
    return worst if worst is not None and worst.default_action == "skip" else None


@lru_cache(maxsize=1)
def _load_pregnancy_rules() -> list[dict[str, Any]]:
    """Drug-class rules of ``pregnancy_contraindications.yaml``."""
    data = load_validated_yaml(_PREGNANCY_CONTRAINDICATIONS_YAML, PregnancyContraindicationsFile)
    return list(data.get("rules", []))


@lru_cache(maxsize=1)
def _pregnancy_rule_ids() -> frozenset[str]:
    return frozenset(str(r["id"]) for r in _load_pregnancy_rules())


def gestational_weeks(state_periods: Sequence[Any], when: date | datetime) -> int | None:
    """Completed weeks of pregnancy on ``when`` (counted from the last menstrual
    period of the pregnancy period open on that day), or None when the patient
    is not pregnant then. ``state_periods`` are the patient's
    ``TemporalStatePeriod`` records."""
    day = when.date() if isinstance(when, datetime) else when
    for period in state_periods or ():
        if getattr(period, "state_type", "") != "pregnancy" or not period.is_active_at(day):
            continue
        lmp = (getattr(period, "metadata", None) or {}).get("lmp") or period.start_date
        return max(0, (day - lmp).days // 7)
    return None


def check_candidate_against_pregnancy(candidate: str, weeks: int | None) -> list[SafetyVerdict]:
    """Non-allowed verdicts of ``candidate`` for a patient ``weeks`` completed
    weeks pregnant (None = not pregnant: no verdict). A rule fires when the
    candidate belongs to one of its ``drug_classes`` and to none of its
    ``exclude_classes`` and ``weeks`` has reached ``from_gestational_week``.
    ``matched_classes`` is ``(drug class, "pregnancy")``."""
    if weeks is None or is_stop_marker(candidate):
        return []
    classes = set(resolve_classes(candidate))
    if not classes:
        return []
    out: list[SafetyVerdict] = []
    for rule in _load_pregnancy_rules():
        if weeks < int(rule["from_gestational_week"]) or classes & set(rule.get("exclude_classes") or ()):
            continue
        matched = next((c for c in rule["drug_classes"] if c in classes), None)
        if matched is None:
            continue
        severity: Severity = rule["severity"]
        out.append(
            SafetyVerdict(
                severity=severity,
                rule_id=rule["id"],
                matched_classes=(str(matched), "pregnancy"),
                matched_active_drug=None,
                rationale_en=language_slot(rule.get("rationale"), "en") or None,
                rationale_ja=language_slot(rule.get("rationale"), "ja") or None,
                substitution_hint=rule.get("substitution_hint"),
            )
        )
    return out


def pregnancy_skip_verdict(candidate: str, patient: Any, when: date | datetime) -> SafetyVerdict | None:
    """The highest-severity pregnancy verdict that drops ``candidate`` for
    ``patient`` on ``when`` (from the patient's ``state_periods``), or None
    when it may be given."""
    weeks = gestational_weeks(getattr(patient, "state_periods", None) or (), when)
    verdicts = check_candidate_against_pregnancy(candidate, weeks)
    worst = max(verdicts, key=lambda v: SEVERITY_RANK[v.severity], default=None)
    return worst if worst is not None and worst.default_action == "skip" else None


# ---------------------------------------------------------------------------
# Alternative substitution
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _load_shared_substitutions() -> dict[str, dict[str, Any]]:
    data = load_validated_yaml(_SHARED_SUBSTITUTION_YAML, DrugSubstitutionFile)
    return data.get("indications", {}) or {}


def _is_already_running(alt_drug: str, active_meds: Sequence[str]) -> bool:
    """Whether ``alt_drug`` is a drug of ``active_meds`` (catalog identity, ``same_drug``); a stop
    marker names a drug that no longer runs (Issue #4249)."""
    from clinosim.codes.drugs import is_same_drug

    return any(not is_stop_marker(active) and is_same_drug(alt_drug, active) for active in active_meds)


def _alt_is_safe(alt_drug: str, active_meds: Sequence[str], allergen_codes: Sequence[str] = ()) -> bool:
    # Issue #4249: a drug already running is no alternative (it would run twice).
    if _is_already_running(alt_drug, active_meds):
        count("drug_safety.alternative.already_running")
        return False
    if check_candidate_against_active(alt_drug, active_meds):
        return False
    # Issue #2924: an alternative the patient is allergic to is no alternative.
    return not any(v.default_action == "skip" for v in check_candidate_against_allergies(alt_drug, allergen_codes))


def _resolve_substitution_display(entry: dict[str, Any]) -> tuple[str, str]:
    """Resolve (en, ja) display for a drug_substitution.yaml alternative.

    Prefer the catalog's resolve_drug when the
    entry carries ``drug_id``; fall back to the legacy ``drug`` /
    ``drug_ja`` fields for entries not yet migrated. The catalog is
    the display SoT once a drug_id is set.
    """
    drug_id = str(entry.get("drug_id") or "")
    if drug_id:
        from clinosim.codes.drugs import resolve_drug

        rec = resolve_drug(drug_id)
        en = rec.names.get("en", "") or ""
        ja = rec.names.get("ja", "") or en
        return en, ja
    from clinosim.codes.drugs import drug_display

    legacy_en = str(entry.get("drug", "") or "")
    return legacy_en, drug_display(legacy_en, "ja") or legacy_en


def _shared_pool_pick(
    indication: str, active_meds: Sequence[str], allergen_codes: Sequence[str] = ()
) -> AlternativeDrug | None:
    shared = _load_shared_substitutions()
    block = shared.get(indication)
    if not block:
        return None
    for idx, entry in enumerate(block.get("alternatives", []) or []):
        drug_en, drug_ja = _resolve_substitution_display(entry)
        if not drug_en or not _alt_is_safe(drug_en, active_meds, allergen_codes):
            continue
        return AlternativeDrug(
            drug=drug_en,
            drug_ja=drug_ja,
            default_dose=entry.get("default_dose", ""),
            default_route=entry.get("default_route", "PO"),
            default_frequency=entry.get("default_frequency", "daily"),
            source_path=(f"modules/drug_safety/reference_data/drug_substitution.yaml#{indication}[{idx}]"),
        )
    return None


def _alternative_name(entry: dict[str, Any]) -> str:
    """English catalog name of a disease-YAML alternative (``drug_id``, else
    the legacy ``drug`` name); ``""`` when neither resolves (Issue #2497)."""
    drug_id = str(entry.get("drug_id") or "")
    if drug_id:
        from clinosim.codes.drugs import drug_display

        return drug_display(drug_id, "en") or ""
    return str(entry.get("drug") or "")


def suggest_alternative(
    candidate: str,
    indication: str | None,
    *,
    active_meds: Sequence[str] = (),
    disease_ctx: Any | None = None,
    country: str,
    allergen_codes: Sequence[str] = (),
) -> AlternativeDrug | None:
    """Pick a conflict-free alternative for ``candidate`` given ``indication``.

    Priority order:
      1. disease_ctx alternatives (``alternatives_by_indication``) matching ``indication``
      2. modules/drug_safety/reference_data/drug_substitution.yaml[indication].alternatives
      3. None (fully skipped — caller must handle)

    Every returned alternative has been re-checked via check_pair against
    every entry in ``active_meds`` and is guaranteed conflict-free; it is
    also not one the patient's ``allergen_codes`` (:func:`allergy_entries`)
    rule out (Issue #2924), and not a drug of ``active_meds`` (Issue #4249:
    acetaminophen PRN beside scheduled acetaminophen ran one drug twice).
    When none remains the result is None and the caller orders nothing.
    """
    if indication is None:
        return None
    # Issue #3234: an indication's pool may rule out whole candidate classes
    # (no analgesic for an antiplatelet), whichever source would supply it.
    not_for = set((_load_shared_substitutions().get(indication) or {}).get("not_for_classes") or ())
    if not_for & set(resolve_classes(candidate)):
        return None

    # Disease-YAML branch — alternatives_by_indication() on the disease protocol.
    if disease_ctx is not None:
        try:
            from clinosim.modules.disease.protocol import alternatives_by_indication

            disease_alts = alternatives_by_indication(disease_ctx, indication, country)
        except (ImportError, AttributeError):
            disease_alts = []
        for idx, entry in enumerate(disease_alts):
            # Disease YAMLs name the alternative by catalog `drug_id`
            # (protocol drugs are catalog ids); `drug` is the legacy name key.
            drug = _alternative_name(entry)
            if not drug or not _alt_is_safe(drug, active_meds, allergen_codes):
                continue
            disease_id = getattr(disease_ctx, "disease_id", "unknown")
            return AlternativeDrug(
                drug=drug,
                drug_ja=japanese_display(drug) or drug,
                default_dose=entry.get("dose", ""),
                default_route="PO",  # disease YAML dose strings encode route inline
                default_frequency="daily",
                source_path=(f"clinosim/modules/disease/reference_data/{disease_id}.yaml#{indication}[{idx}]"),
            )

    # Shared-pool fallback
    return _shared_pool_pick(indication, active_meds, allergen_codes)
