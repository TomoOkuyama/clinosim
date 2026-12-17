"""Keep LOINC out of the elements where a country's practice codes with another system.

A country that has ``locale/<cc>/code_mapping_loinc.yaml`` (read through :mod:`clinosim.locale.loinc_policy`) lists the
elements whose LOINC coding is dropped or replaced: a laboratory result (JLAC10 stays), a report or order code, a
document type or section code. This pass applies the rules to a finished FHIR resource; builders keep emitting the
international coding and never branch on the country. A LOINC coding no rule names (a category fixed by a profile, a
questionnaire instrument, a vital sign) is left alone. Runs on every resource after the other finishing passes.
"""

from __future__ import annotations

from typing import Any

from clinosim.codes import get_system_uri
from clinosim.countries import lang_for
from clinosim.locale.loinc_policy import LoincPolicy, LoincRule, TargetCode, load_loinc_policy
from clinosim.modules.output.fhir_r4.lib.common import system_coding

__all__ = ["apply_country_loinc_policy"]

LOINC_URI = get_system_uri("loinc")


def _is_loinc(coding: Any) -> bool:
    return isinstance(coding, dict) and coding.get("system") == LOINC_URI


def _category_codes(resource: dict[str, Any]) -> set[str]:
    """Every code of the resource's ``category`` codings."""
    return {
        str(c.get("code"))
        for concept in resource.get("category") or []
        if isinstance(concept, dict)
        for c in concept.get("coding") or []
        if isinstance(c, dict)
    }


def _rule_for(rules: tuple[LoincRule, ...], element: str, categories: set[str]) -> LoincRule | None:
    for rule in rules:
        if rule.element == element and (not rule.category or categories & set(rule.category)):
            return rule
    return None


def _concepts(node: Any, parts: list[str]) -> list[dict[str, Any]]:
    """The CodeableConcepts at the dotted ``parts`` below ``node`` (lists are walked, positions are not named)."""
    if isinstance(node, list):
        return [c for item in node for c in _concepts(item, parts)]
    if not isinstance(node, dict):
        return []
    if not parts:
        return [node] if isinstance(node.get("coding"), list) else []
    return _concepts(node.get(parts[0]), parts[1:])


def _target_coding(target: TargetCode, lang: str) -> dict[str, Any]:
    return system_coding(target.system, target.code, lang)


def _apply(concept: dict[str, Any], rule: LoincRule, policy: LoincPolicy, lang: str) -> None:
    """Rewrite one CodeableConcept in place by ``rule``."""
    codings = concept["coding"]
    loinc = [c for c in codings if _is_loinc(c)]
    if not loinc:
        return
    kept = [c for c in codings if not _is_loinc(c)]
    added: list[dict[str, Any]] = []
    if rule.action == "drop_if_coded":
        if not kept:
            return
    elif rule.action == "replace" and rule.to:
        added.append(_target_coding(rule.to, lang))
    elif rule.action in ("map", "map_or_keep"):
        table = policy.tables[rule.table or ""]
        mapped = [(c, table.get(str(c.get("code")))) for c in loinc]
        if rule.action == "map_or_keep":
            # A LOINC coding without an entry stays; one with an entry is replaced.
            kept += [c for c, target in mapped if target is None]
        added = [_target_coding(target, lang) for _, target in mapped if target is not None]
    present = {(c.get("system"), c.get("code")) for c in kept}
    for new in added:
        if (new["system"], new["code"]) not in present:
            kept.append(new)
            present.add((new["system"], new["code"]))
    if kept:
        concept["coding"] = kept
    else:
        del concept["coding"]


def apply_country_loinc_policy(resource: dict[str, Any], country: str) -> None:
    """Apply the LOINC rule of ``country`` to ``resource`` in place; a country with no rule file is left untouched."""
    policy = load_loinc_policy(country)
    if policy is None:
        return
    rules = policy.rules_for(str(resource.get("resourceType", "")))
    if not rules:
        return
    categories = _category_codes(resource)
    lang = lang_for(country)
    for element in sorted({r.element for r in rules}):
        rule = _rule_for(rules, element, categories)
        if rule is None:
            continue
        for concept in _concepts(resource, element.split(".")):
            _apply(concept, rule, policy, lang)
