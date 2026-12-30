"""A medication route has one token (Issue #5367): every YAML ``route`` is written as it, the parser
returns it, and each token has a display in every output language."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

import clinosim
from clinosim.codes.route import (
    CANONICAL_ROUTES,
    ROUTE_ALIASES,
    canonical_route,
    iter_route_values,
    validate_yaml_route_value,
)
from clinosim.modules.order.dose_text import RouteVariant, parse_route

pytestmark = pytest.mark.unit

_ROOT = Path(clinosim.__file__).parent


def _default_routes(data: object):
    if isinstance(data, dict):
        for key, value in data.items():
            if key == "default_route" and isinstance(value, str):
                yield value
            else:
                yield from _default_routes(value)
    elif isinstance(data, list):
        for item in data:
            yield from _default_routes(item)


def test_every_yaml_route_is_written_as_its_token():
    """All YAML files, not only the three kinds a loader checks."""
    checked = 0
    for path in sorted(_ROOT.rglob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        for raw in [*iter_route_values(data), *_default_routes(data)]:
            validate_yaml_route_value(raw, source=str(path.relative_to(_ROOT)))
            checked += 1
    assert checked > 600


@pytest.mark.parametrize(
    ("written", "token"),
    [("topical", "TOPICAL"), ("inhaled", "INH"), ("INHALATION", "INH"), ("NEBULIZED", "NEB"), ("po", "PO")],
)
def test_another_spelling_is_rejected_with_the_token_to_write(written, token):
    with pytest.raises(ValueError, match=f"write '{token}'"):
        validate_yaml_route_value(written, source="test")


def test_an_unknown_route_is_rejected():
    with pytest.raises(ValueError, match="unknown route value"):
        validate_yaml_route_value("PPO", source="test")


def test_an_alias_names_a_token_and_is_not_one():
    assert set(ROUTE_ALIASES.values()) <= CANONICAL_ROUTES
    assert not set(ROUTE_ALIASES) & CANONICAL_ROUTES


def test_tokens_are_upper_case():
    assert all(token == token.upper() for token in CANONICAL_ROUTES)


@pytest.mark.parametrize(
    ("text", "token"),
    [
        ("2 puffs inhaled q4h", "INH"),
        ("2.5mg nebulized q4h", "NEB"),
        ("500mg po bid", "PO"),
        ("apply topical", "TOPICAL"),
    ],
)
def test_the_dose_text_parser_returns_the_token(text, token):
    assert parse_route(text, variant=RouteVariant.ORDER) == token
    assert token in CANONICAL_ROUTES


def test_canonical_route_resolves_case_and_alias():
    assert canonical_route(" inhaled ") == "INH"
    assert canonical_route("iv") == "IV"
    assert canonical_route(None) == ""


def test_every_token_has_a_japanese_text():
    """The route text of JP output never falls back to the English token."""
    from clinosim.modules.output.fhir_r4.lib.localization import ROUTE_TEXT

    missing = sorted(token for token in CANONICAL_ROUTES if not ROUTE_TEXT.get(token, "ja"))
    assert missing == []
