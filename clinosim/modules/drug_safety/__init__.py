"""clinosim.modules.drug_safety — contraindication gate + alternative substitution.

See docs/superpowers/specs/2026-09-03-drug-safety-module-design.md for design.
"""

from clinosim.modules.drug_safety.active_medications import active_medications
from clinosim.modules.drug_safety.classifier import (
    canonical_name,
    japanese_display,
    resolve_classes,
)
from clinosim.modules.drug_safety.demographic import (
    DemographicVerdict,
    check_demographic_gate,
)
from clinosim.modules.drug_safety.engine import (
    AlternativeDrug,
    acs_plan_action,
    acs_plan_p2y12_alternative,
    acs_plan_p2y12_names,
    acs_plan_verdict,
    allergy_entries,
    allergy_skip_verdict,
    check_candidate_against_active,
    check_candidate_against_allergies,
    check_candidate_against_disease_state,
    check_pair,
    condition_entries,
    conflict_display,
    discharge_reconciliation_keeps,
    discharge_reconciliation_keeps_taken,
    discharge_reconciliation_rules,
    drugs_yielding_to,
    limit_triple_antithrombotic,
    reconciliation_drops_candidate,
    reconciliation_keeps_candidate,
    reconciliation_keeps_taken,
    rule_keeps,
    rule_kind,
    suggest_alternative,
    yield_stop_entry,
    yield_stop_intent,
)
from clinosim.modules.drug_safety.verdict import (
    SEVERITY_RANK,
    SafetySkipEntry,
    SafetyVerdict,
    Severity,
)

__all__ = [
    "SEVERITY_RANK",
    "AlternativeDrug",
    "DemographicVerdict",
    "SafetySkipEntry",
    "SafetyVerdict",
    "Severity",
    "acs_plan_action",
    "acs_plan_p2y12_alternative",
    "acs_plan_p2y12_names",
    "acs_plan_verdict",
    "active_medications",
    "allergy_entries",
    "allergy_skip_verdict",
    "canonical_name",
    "check_candidate_against_active",
    "check_candidate_against_allergies",
    "check_candidate_against_disease_state",
    "check_demographic_gate",
    "check_pair",
    "condition_entries",
    "conflict_display",
    "discharge_reconciliation_keeps",
    "discharge_reconciliation_keeps_taken",
    "discharge_reconciliation_rules",
    "drugs_yielding_to",
    "japanese_display",
    "limit_triple_antithrombotic",
    "reconciliation_drops_candidate",
    "reconciliation_keeps_candidate",
    "reconciliation_keeps_taken",
    "resolve_classes",
    "rule_keeps",
    "rule_kind",
    "suggest_alternative",
    "yield_stop_entry",
    "yield_stop_intent",
]
