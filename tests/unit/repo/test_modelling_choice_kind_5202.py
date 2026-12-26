"""A data file whose comments call a value a modelling choice records it in ``metadata.sources``."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import clinosim
from clinosim.datafiles import data_metadata

pytestmark = pytest.mark.unit

_ROOT = Path(clinosim.__file__).parent

#: The phrases, in comments, by which a data file says a value has no external source.
_PHRASE = re.compile(
    r"modell?ing (?:choices?|conventions?)|conventions? of (?:this|the) simulator|"
    r"simulator(?:'s)? (?:own )?conventions?|clinosim conventions?|"
    r"modell?ing assumptions?|モデル(?:化|リング)?上の(?:選択|仮定)|本シミュレータの(?:規約|取り決め)",
    re.IGNORECASE,
)

# Configuration and prompt templates, checked or parsed as a whole (the hospital
# files against their strict model), so a metadata block does not belong in them;
# the comment is their only mark.
_PARSED_DIRECTLY = (
    "config/determinism.yaml",
    "config/hospital_",
    "config/us.yaml",
    "config/japan.yaml",
    "config/llm_service",
    "modules/llm_service/prompts/",
)

# To be marked: these were being changed on other branches when the kind was added.
_NOT_YET_MARKED = {
    "config/fhir_load.yaml",
    "modules/clinical_course/reference_data/course_time_scale.yaml",
    "modules/disease/reference_data/acute_mi.yaml",
    "modules/drug_safety/reference_data/contraindications.yaml",
}


def _comments(text: str) -> str:
    """The comment text of a YAML file, joined so a phrase may wrap over two lines."""
    lines = text.splitlines()
    return " ".join(ln[ln.index("#") + 1 :].strip() for ln in lines if re.match(r"\s*#", ln) or " # " in ln)


def _says_modelling_choice() -> list[str]:
    found = []
    for path in sorted(_ROOT.rglob("*.yaml")):
        rel = path.relative_to(_ROOT).as_posix()
        if rel.startswith(_PARSED_DIRECTLY) or rel in _NOT_YET_MARKED:
            continue
        if _PHRASE.search(_comments(path.read_text(encoding="utf-8"))):
            found.append(rel)
    return found


@pytest.mark.parametrize("rel", _says_modelling_choice())
def test_a_stated_modelling_choice_is_recorded(rel: str) -> None:
    kinds = [s["kind"] for s in data_metadata(_ROOT / rel).get("sources", [])]
    assert "modelling_choice" in kinds, f"{rel}: add a metadata.sources entry of kind modelling_choice"


@pytest.mark.parametrize("comment", ["# a modeling\n# choice", "x: 1  # a simulator convention"])
def test_the_phrase_is_found_across_lines_and_at_line_end(comment: str) -> None:
    assert _PHRASE.search(_comments(comment))
