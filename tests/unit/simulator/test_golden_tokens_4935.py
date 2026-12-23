"""Issue #4935: a reference narrative stores the system and code of an owner's name, never the name.

The token step (``clinosim/simulator/golden_tokens.py``) is tested on synthetic names first (no owner text in this
file), then against the user's installed owner files, where the expected name is read at run time.
"""

from __future__ import annotations

import pytest

from clinosim.simulator import golden_tokens
from tests.owner_names import MHLW, SSK, WHO, mhlw_name, ssk_name, who_title

pytestmark = pytest.mark.unit


@pytest.fixture()
def synthetic(monkeypatch: pytest.MonkeyPatch) -> None:
    """Two made-up names, one a prefix of the other, as the only owner names."""
    tokens = {"Alpha beta gamma delta": "{icd-10:X1}", "Alpha beta gamma delta epsilon": "{icd-10:X2}"}
    monkeypatch.setattr(golden_tokens, "owner_tokens", lambda: tokens)
    golden_tokens._index.cache_clear()
    yield
    golden_tokens._index.cache_clear()


def test_the_longest_name_at_a_position_wins_and_text_around_it_is_kept(synthetic: None) -> None:
    """A document is walked through lists and mappings; every string is tokenised, the rest is unchanged."""
    document = {
        "a": "see Alpha beta gamma delta epsilon here",
        "b": ["Alpha beta gamma delta.", 3, None],
        "c": {"d": "nothing to replace"},
    }
    assert golden_tokens.normalize(document) == {
        "a": "see {icd-10:X2} here",
        "b": ["{icd-10:X1}.", 3, None],
        "c": {"d": "nothing to replace"},
    }
    assert golden_tokens.normalize(golden_tokens.normalize(document)) == golden_tokens.normalize(document)


def test_the_length_rule_separates_an_ordinary_word_from_a_name() -> None:
    """Short words are ordinary: Japanese under 8 characters and English under 16 are never owner text."""
    assert not golden_tokens.is_long_enough("肺炎") and not golden_tokens.is_long_enough("Heart failure")
    assert golden_tokens.is_long_enough("a" * 16) and golden_tokens.is_long_enough("あ" * 8)
    assert not golden_tokens.is_long_enough("a" * 15) and not golden_tokens.is_long_enough("あ" * 7)


def test_the_ordinary_terms_of_the_policy_are_listed_with_a_reason() -> None:
    """Every ordinary term is long enough to need the listing (a shorter one never needs it) and is not empty."""
    terms = golden_tokens.ordinary_terms()
    assert terms and all(golden_tokens.is_long_enough(t) for t in terms)


@pytest.mark.needs_fetched(MHLW, WHO, SSK)
def test_an_owner_name_becomes_its_system_and_code_and_an_ordinary_word_stays() -> None:
    """Names read from the installed files turn into ``{system:code}``; a name also found in a bundled file, an ordinary
    term and a short word are left as they are."""
    sets = golden_tokens.owner_text_sets()
    name, code = next(iter(sets["icd-10-mhlw"].items()))
    assert mhlw_name(code) == name
    assert golden_tokens.normalize(f"x {name} y") == "x {icd-10-mhlw:" + code + "} y"
    who_name, who_code = next(iter(sets["icd-10"].items()))
    assert who_title(who_code) == who_name
    ssk_text, ssk_code = next(iter(sets["ssk"].items()))
    assert ssk_name(ssk_code) == ssk_text
    assert golden_tokens.normalize(ssk_text) == golden_tokens.owner_tokens()[ssk_text]
    bundled = next(t for t in sorted(golden_tokens.bundled_texts()) if golden_tokens.is_long_enough(t))
    assert golden_tokens.normalize(bundled) == bundled
    ordinary = sorted(golden_tokens.ordinary_terms())[0]
    assert golden_tokens.normalize(ordinary) == ordinary
    assert golden_tokens.normalize("肺炎 and Heart") == "肺炎 and Heart"


@pytest.mark.needs_fetched(MHLW, WHO, SSK)
def test_no_token_can_be_read_back_as_an_owner_name() -> None:
    """A token holds a system and a code only, so a normalised document holds no name of the three owners."""
    for token in list(golden_tokens.owner_tokens().values())[:2000]:
        assert token.startswith("{") and token.endswith("}") and token.count(":") == 1
        assert golden_tokens.normalize(token) == token
