"""The JP HbA1c analyte is the NGSP analyte (Issue #3164); its name is read from the fetched package (issue 4927)."""

from __future__ import annotations

import pytest

from clinosim.codes import lookup as code_lookup
from clinosim.locale.loader import load_code_mapping

pytestmark = [pytest.mark.unit, pytest.mark.needs_fetched("jpfhir-terminology")]


def test_jp_hba1c_is_the_ngsp_analyte() -> None:
    code = load_code_mapping("lab", "JP")["HbA1c"]
    assert code == "3D046"
    assert "NGSP" in code_lookup("jlac10", code, "ja")
