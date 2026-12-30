"""The country rule that decides what replaces a SNOMED CT concept in a country's output.

SNOMED CT is required for US generation only. A country whose profile has the feature ``snomed_ct`` switched off
(``locale/<cc>/country.yaml``) emits no SNOMED CT coding. This module reads the country's rule
file ``locale/<cc>/code_mapping_snomed.yaml`` and answers, for one SNOMED CT concept identifier, what the country
writes instead: a code of a code system of its own, clinosim's own wording, or nothing. The identifier is a key of
clinosim's own concepts (``concepts`` in the file); the file never holds a SNOMED CT description.

The FHIR walker that applies the rule is ``modules/output/fhir_r4/post_process/snomed_policy.py``; this module only
loads and validates the data, so it imports ``clinosim.codes``, ``clinosim.countries`` and ``clinosim.datafiles`` only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

from clinosim.datafiles import load_validated_yaml
from clinosim.locale._io import _country_dir
from clinosim.locale.localized import localized

__all__ = [
    "ElementRule",
    "JpCode",
    "SnomedConcept",
    "SnomedPolicy",
    "load_snomed_policy",
    "snomed_concept_label",
    "snomed_text",
    "snomed_wording",
]


class _JpCodeModel(BaseModel):
    """A code of a code system of clinosim's registry (``system`` is a registry key)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    system: str = Field(min_length=1)
    code: str = Field(min_length=1)
    display: bool = True


class _ConceptModel(BaseModel):
    """One concept of the rule file: its identifiers, wording and optional replacement code."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    snomed: list[str] = Field(min_length=1)
    text: dict[str, str] = Field(default_factory=dict)
    jp: _JpCodeModel | None = None
    jp_at: dict[str, _JpCodeModel] = Field(default_factory=dict)

    @field_validator("snomed")
    @classmethod
    def _identifiers(cls, value: list[str]) -> list[str]:
        for item in value:
            if not item.isdigit():
                raise ValueError(f"a concept identifier is digits only, got {item!r}")
        return value


class _ElementModel(BaseModel):
    """A rule for one element path (resource type and dotted path)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    uncoded: str = "text"
    jp_code: bool = True

    @field_validator("uncoded")
    @classmethod
    def _uncoded(cls, value: str) -> str:
        if value not in ("text", "omit"):
            raise ValueError(f"uncoded is 'text' or 'omit', got {value!r}")
        return value


class _PolicyFile(BaseModel):
    """The whole rule file."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    elements: dict[str, _ElementModel] = Field(default_factory=dict)
    concepts: dict[str, _ConceptModel]


@dataclass(frozen=True)
class JpCode:
    """A code that replaces a SNOMED CT code: a clinosim code-system key and the code; ``display`` is False when the
    coding carries no display text (the package spells its display differently from the text a reader expects)."""

    system: str
    code: str
    display: bool = True


@dataclass(frozen=True)
class ElementRule:
    """What an element does when no replacement code remains: ``uncoded`` is ``text`` (keep the wording) or
    ``omit`` (drop the element); ``jp_code`` is False when the element never takes a replacement code."""

    uncoded: str = "text"
    jp_code: bool = True


@dataclass(frozen=True)
class SnomedConcept:
    """A concept of the rule file: slug, wording and the replacement code (overall and per element path)."""

    slug: str
    text: dict[str, str]
    jp: JpCode | None
    jp_at: dict[str, JpCode] = field(default_factory=dict)

    def code_for(self, element: str) -> JpCode | None:
        """The replacement code of this concept at ``element`` (``jp_at`` first, then ``jp``)."""
        return self.jp_at.get(element) or self.jp


@dataclass(frozen=True)
class SnomedPolicy:
    """The loaded rule of one country: concepts by SNOMED CT identifier and the element rules."""

    by_id: dict[str, SnomedConcept]
    elements: dict[str, ElementRule]

    def concept(self, code: str) -> SnomedConcept | None:
        """The concept a SNOMED CT identifier stands for, or ``None`` when the file does not list it."""
        return self.by_id.get(str(code))

    def element_rule(self, element: str) -> ElementRule:
        """The rule of an element path (the default rule when the path has none)."""
        return self.elements.get(element, ElementRule())


def _jp(model: _JpCodeModel | None) -> JpCode | None:
    return JpCode(model.system, model.code, model.display) if model else None


@lru_cache(maxsize=8)
def load_snomed_policy(country: str) -> SnomedPolicy:
    """The SNOMED CT replacement rule of ``country`` from ``locale/<cc>/code_mapping_snomed.yaml``.

    A country with no such file gets an empty rule: every SNOMED CT coding is dropped and the element keeps its
    text. A SNOMED CT identifier listed under two concepts raises ``ValueError``.
    """
    path = _country_dir(country) / "code_mapping_snomed.yaml"
    if not path.exists():
        return SnomedPolicy({}, {})
    data = _PolicyFile.model_validate(load_validated_yaml(path, _PolicyFile))
    by_id: dict[str, SnomedConcept] = {}
    for slug, model in data.concepts.items():
        concept = SnomedConcept(
            slug,
            dict(model.text),
            _jp(model.jp),
            {k: JpCode(v.system, v.code, v.display) for k, v in model.jp_at.items()},
        )
        for ident in model.snomed:
            if ident in by_id:
                raise ValueError(f"{path.name}: identifier {ident} is listed under {by_id[ident].slug} and {slug}")
            by_id[ident] = concept
    elements = {k: ElementRule(v.uncoded, v.jp_code) for k, v in data.elements.items()}
    return SnomedPolicy(by_id, elements)


class _WordingFile(BaseModel):
    """``locale/shared/snomed_text_wording.yaml``: clinosim's wording of a concept identifier by language."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    concepts: dict[str, dict[str, str]]


_WORDING_YAML = Path(__file__).resolve().parent / "shared" / "snomed_text_wording.yaml"


@lru_cache(maxsize=1)
def _load_wording() -> dict[str, dict[str, str]]:
    return _WordingFile.model_validate(load_validated_yaml(_WORDING_YAML, _WordingFile)).concepts


def snomed_wording(code: str, lang: str) -> str:
    """clinosim's own wording of the SNOMED CT identifier ``code`` in ``lang``, for a text a person reads, or ``""``.

    It replaces the preferred term in ``text`` only, never in ``coding.display`` (Issue #4954).
    """
    from clinosim.countries import normalize_lang

    return _load_wording().get(str(code), {}).get(normalize_lang(lang), "")


def snomed_concept_label(code: str, country: str, lang: str) -> str:
    """The wording ``country`` uses in ``lang`` for the SNOMED CT identifier ``code``: the country's own wording
    (then English, if the file gives one), or ``""`` when the rule file has none. A caller never falls back to a
    SNOMED CT text."""
    concept = load_snomed_policy(country).concept(code)
    return localized(concept.text, lang) if concept else ""


def snomed_text(code: str, lang: str) -> str:
    """The wording of the SNOMED CT identifier ``code`` in ``lang`` for running text (narrative, CSV, a report line).

    The wording of ``snomed_text_wording.yaml`` comes first.
    A language other than English reads clinosim's own wording from the rule file of the country that writes that
    language (``code_mapping_snomed.yaml``); English, and a concept the file does not list, read the SNOMED CT
    registry display (English, never another language). ``""`` when neither has one.
    """
    from clinosim.codes import display
    from clinosim.countries import lang_for, normalize_lang
    from clinosim.country_profile import supported_countries

    code = str(code or "")
    if not code:
        return ""
    wanted = normalize_lang(lang)
    reworded = snomed_wording(code, wanted)
    if reworded:
        return reworded
    for country in supported_countries():
        if lang_for(country) == wanted:
            own = snomed_concept_label(code, country, wanted)
            if own:
                return own
    shown = display("snomed-ct", code, wanted)
    if shown:
        return shown
    if wanted == normalize_lang("en"):  # no SNOMED CT content installed: clinosim's own English label, if any
        for country in supported_countries():
            own = snomed_concept_label(code, country, wanted)
            if own:
                return own
    return ""
