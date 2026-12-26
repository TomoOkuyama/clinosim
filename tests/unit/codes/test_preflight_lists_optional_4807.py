"""The preflight message names the optional sources the country fetch also downloads (Issue #4807)."""

from __future__ import annotations

import pytest

from clinosim.codes import fetched

pytestmark = pytest.mark.unit


def test_the_jp_fetch_names_what_it_also_downloads() -> None:
    assert fetched.fetched_along("jp") == ["icd10-who"]
    assert fetched.fetched_along("us") == []
    source = fetched.required_sources("jp")[0]
    text = fetched.render_missing([fetched.Missing(source, "not-installed")], "jp")
    assert "icd10-who" in text
