"""A procedure of a follow-up or of a scheduled visit is named by its id in the procedure catalog
(Issue #5360): the id is what the record keeps, and the catalog gives the name in each language."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

import clinosim
from clinosim.codes.procedures import catalog_procedure_types, procedure_type_display
from clinosim.codes.snomed import snomed_for_phrase
from clinosim.locale.loaders.clinical import _check_followup_procedure_types, load_chronic_followup
from clinosim.modules.encounter.protocol import VisitProcedure

pytestmark = pytest.mark.unit

_ROOT = Path(clinosim.__file__).parent


def _followup_procedures() -> list[dict]:
    return [
        entry
        for block in load_chronic_followup().values()
        if isinstance(block, dict)
        for entry in block.get("procedures") or []
    ]


def _visit_procedures() -> list[dict]:
    found: list[dict] = []
    for path in sorted((_ROOT / "modules" / "encounter" / "reference_data").glob("*.yaml")):
        found.extend((yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("procedures") or [])
    return found


def test_every_procedure_is_named_by_a_catalog_id_and_carries_no_name_of_its_own():
    entries = _followup_procedures() + _visit_procedures()
    assert len(entries) >= 9, "the walk found too few procedures; the key or the tree moved"
    for entry in entries:
        assert entry["type"] in catalog_procedure_types(), entry
        assert "name" not in entry, entry


def test_the_snomed_code_found_from_the_id_is_the_one_the_entry_states():
    """``Procedure.code`` takes its SNOMED CT coding from the recorded type (``snomed_for_phrase``)."""
    for entry in _followup_procedures() + _visit_procedures():
        assert snomed_for_phrase(entry["type"]) == entry["snomed"], entry


def test_the_catalog_names_each_id_in_both_languages():
    for entry in _followup_procedures() + _visit_procedures():
        english = procedure_type_display(entry["type"], "en")
        assert english and "_" not in english and english != entry["type"].replace("_", " ")
        assert procedure_type_display(entry["type"], "ja") != english


def test_a_name_in_place_of_an_id_stops_the_load():
    with pytest.raises(ValueError, match="'Colonoscopy' is not an id of the procedure catalog"):
        _check_followup_procedure_types({"C18": {"procedures": [{"type": "Colonoscopy"}]}})
    with pytest.raises(ValidationError, match="'Hemodialysis' is not an id of the procedure catalog"):
        VisitProcedure(code="90935", snomed="302497006", type="Hemodialysis", duration_minutes=240)
    assert VisitProcedure(code="90935", snomed="302497006", type="hemodialysis", duration_minutes=240).type == (
        "hemodialysis"
    )
