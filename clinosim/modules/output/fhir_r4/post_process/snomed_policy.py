"""Keep SNOMED CT out of the output of a country that has not switched it on.

SNOMED CT is required for US generation only (``features.snomed_ct`` of the country profile). For any other country
this pass rewrites every SNOMED CT coding of a finished FHIR resource by the country's rule
(``locale/<cc>/code_mapping_snomed.yaml``, read through :mod:`clinosim.locale.snomed_policy`):

- a concept with a code of the country's own code system gets that coding in place of the SNOMED CT coding (a
  coding already present is not repeated);
- any other SNOMED CT coding is dropped and the CodeableConcept keeps its ``text``, taken from the country's own
  wording when the builder wrote no text of the country's language;
- a CodeableConcept left with no coding and no text is removed from its parent, and an element whose rule says
  ``uncoded: omit`` is removed when no coding remains.

The pass is the only place that decides this per country; builders keep emitting the one international coding and
never branch on the country. It runs on every resource after the other finishing passes, so a coding added by any
of them is covered.
"""

from __future__ import annotations

from typing import Any

from clinosim.codes import get_system_uri
from clinosim.countries import lang_for
from clinosim.country_profile import country_profile
from clinosim.locale.localized import localized
from clinosim.locale.snomed_policy import JpCode, SnomedConcept, SnomedPolicy, load_snomed_policy
from clinosim.modules.output.fhir_r4.lib.common import system_coding

__all__ = ["apply_country_snomed_policy", "is_snomed_free_for"]

SNOMED_URI = get_system_uri("snomed-ct")

# Marks a member that the rewrite removes.
_DROP = object()


def is_snomed_free_for(country: str) -> bool:
    """True when ``country`` emits no SNOMED CT coding (its profile has ``snomed_ct`` switched off)."""
    return not country_profile(country).has_feature("snomed_ct")


def _is_snomed(coding: Any) -> bool:
    return isinstance(coding, dict) and coding.get("system") == SNOMED_URI and "code" in coding


def _has_snomed(node: Any) -> bool:
    """Whether ``node`` is a CodeableConcept that carries a SNOMED CT coding."""
    return (
        isinstance(node, dict) and isinstance(node.get("coding"), list) and any(_is_snomed(c) for c in node["coding"])
    )


def _replacement(jp: JpCode, lang: str) -> dict[str, Any]:
    """The coding of the country's own code system that replaces a SNOMED CT coding."""
    coding = system_coding(jp.system, jp.code, lang)
    if not jp.display:
        coding.pop("display", None)
    return coding


def _rewrite_concept(node: dict[str, Any], element: str, policy: SnomedPolicy, lang: str) -> bool:
    """Rewrite one CodeableConcept in place; True when nothing is left of it (no coding and no text, or an
    ``uncoded: omit`` element with no coding)."""
    rule = policy.element_rule(element)
    kept: list[Any] = []
    added: list[dict[str, Any]] = []
    english: set[str] = set()
    concept: SnomedConcept | None = None
    for coding in node["coding"]:
        if not _is_snomed(coding):
            kept.append(coding)
            continue
        found = policy.concept(str(coding["code"]))
        concept = concept or found
        english.add(str(coding.get("display", "")))
        jp = found.code_for(element) if found and rule.jp_code else None
        if jp:
            added.append(_replacement(jp, lang))
    present = {(c.get("system"), c.get("code")) for c in kept if isinstance(c, dict)}
    # A coding of a system the builder already wrote wins over the replacement (a profile slice holds one coding of
    # its system, e.g. the one receipt code of Procedure.code; Issue #4982).
    systems = {c.get("system") for c in kept if isinstance(c, dict)}
    for new in added:
        if (new.get("system"), new.get("code")) not in present and new.get("system") not in systems:
            kept.append(new)
            present.add((new.get("system"), new.get("code")))
    if kept:
        node["coding"] = kept
    else:
        del node["coding"]
    # The builder's text stays unless it is missing or is only the SNOMED CT English display; the country's own
    # wording then takes its place.
    own = localized(concept.text, lang) if concept else ""
    if own and (not node.get("text") or node["text"] in english):
        node["text"] = own
    if not kept and rule.uncoded == "omit":
        return True
    return not kept and not node.get("text") and set(node) <= {"coding", "text"}


def _visit(value: Any, path: str, policy: SnomedPolicy, lang: str) -> Any:
    """The rewritten ``value`` below the element ``path``, or ``_DROP`` when nothing is left of it."""
    if isinstance(value, list):
        kept = [r for r in (_visit(item, path, policy, lang) for item in value) if r is not _DROP]
        return kept if kept or not value else _DROP
    if not isinstance(value, dict):
        return value
    if _is_snomed(value):
        concept = policy.concept(str(value["code"]))
        jp = concept.code_for(path) if concept and policy.element_rule(path).jp_code else None
        return _replacement(jp, lang) if jp else _DROP
    if _has_snomed(value) and _rewrite_concept(value, path, policy, lang):
        return _DROP
    had = bool(value)
    for key in list(value):
        result = _visit(value[key], f"{path}.{key}", policy, lang)
        if result is _DROP:
            del value[key]
        else:
            value[key] = result
    return value if value or not had else _DROP


def apply_country_snomed_policy(resource: dict[str, Any], country: str) -> None:
    """Remove the SNOMED CT codings of ``resource`` when ``country`` has not switched SNOMED CT on, in place.

    The element path of a rule is the resource type and the dotted member names (``Specimen.type``,
    ``MedicationRequest.dosageInstruction.route``), without list positions. A country that emits SNOMED CT
    (``snomed_ct`` on) is left untouched.
    """
    if not is_snomed_free_for(country):
        return
    policy = load_snomed_policy(country)
    path = str(resource.get("resourceType", ""))
    for key in list(resource):
        result = _visit(resource[key], f"{path}.{key}", policy, lang_for(country))
        if result is _DROP:
            del resource[key]
        else:
            resource[key] = result
