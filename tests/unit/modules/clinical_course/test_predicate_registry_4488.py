"""The named-predicate registry and the risk-factor vocabulary on it (Issue #4488)."""

from __future__ import annotations

import re

import pytest

from clinosim.modules.clinical_course import complication_risk_conditions as vocab
from clinosim.modules.clinical_course.complication_risk_conditions import (
    RISK_FACTOR_COMPARISON_OPS,
    RISK_FACTOR_COMPARISON_VARS,
)
from clinosim.modules.clinical_course.engine import (
    RISK_FACTOR_PREDICATES,
    planned_risk_factor_report,
    validate_complication_risk_factors,
)
from clinosim.modules.clinical_course.predicates import (
    PLANNED,
    Comparison,
    PredicateRegistry,
    compare,
    parse_comparison,
)

pytestmark = pytest.mark.unit

# The two comparison forms accepted today, written out as the regexes they were.
_RISK_FACTOR_RE = re.compile(r"^\s*([a-z_]+)\s*(<=|>=|<|>)\s*(-?\d+(?:\.\d+)?)\s*$")
_ARCHETYPE_RE = re.compile(r"^\s*(\w+)\s*(<=|>=|<|>|==)\s*(-?\d+(?:\.\d+)?)\s*$")
_SAMPLES = (
    "age >= 65",
    "age==3",
    " renal_function<0.5 ",
    "volume_status <= -0.4",
    "Inflammation_level > 0.5",
    "prior_dka_episodes >= 2",
    "x2 > 1",
    "immune_reactivity < 0.7",
    "a > b",
    "a => 1",
    "a > 1.",
    "a > .5",
    "a > 1.25\n",
    "a < -0",
    "",
    "obesity",
)


@pytest.mark.parametrize(
    ("pattern", "allowed_vars", "allowed_ops"),
    [
        (_RISK_FACTOR_RE, RISK_FACTOR_COMPARISON_VARS, RISK_FACTOR_COMPARISON_OPS),
        (_ARCHETYPE_RE, r"\w+", ("<=", ">=", "<", ">", "==")),
    ],
)
def test_parse_comparison_reproduces_each_accepted_syntax(pattern, allowed_vars, allowed_ops) -> None:
    for text in _SAMPLES:
        m = pattern.match(text)
        expected = Comparison(m.group(1), m.group(2), float(m.group(3))) if m else None
        assert parse_comparison(text, allowed_vars=allowed_vars, allowed_ops=allowed_ops) == expected, text


def test_compare_applies_each_operator() -> None:
    assert compare("<", 1, 2) and compare("<=", 2, 2) and compare(">", 3, 2) and compare(">=", 2, 2)
    assert compare("==", 2.0, 2) and not compare("==", 2.1, 2)


def test_first_registered_step_wins() -> None:
    registry: PredicateRegistry[int] = PredicateRegistry("demo")
    registry.add_family("x_<n>", "family", lambda name: (lambda n: True) if name.startswith("x_") else None)
    registry.add_names("exact", ["x_1", "y"], lambda name: lambda n: False)
    registry.add_names(PLANNED, ["z"], lambda name: lambda n: True)
    assert registry.resolve("x_1").kind == "family"
    assert registry.resolve("y").kind == "exact"
    assert registry.resolve("q") is None
    planned = registry.resolve("z")
    assert planned.kind == PLANNED and planned.evaluate(0) is False


def test_every_exact_name_is_out_of_reach_of_the_comparison_form() -> None:
    """The exact names follow the comparison family in the chain; none may parse as a comparison."""
    for name in RISK_FACTOR_PREDICATES.exact_names():
        assert (
            parse_comparison(name, allowed_vars=RISK_FACTOR_COMPARISON_VARS, allowed_ops=RISK_FACTOR_COMPARISON_OPS)
            is None
        )


def test_declared_context_conditions_are_the_planned_entries() -> None:
    assert RISK_FACTOR_PREDICATES.names_of_kind(PLANNED) == vocab.CONTEXT_CONDITIONS
    for name in vocab.CONTEXT_CONDITIONS:
        assert RISK_FACTOR_PREDICATES.resolve(name).kind == PLANNED


def test_unknown_risk_factor_fails_naming_file_and_key_path() -> None:
    complications = [
        {"name": "delirium", "risk_factors": [{"condition": "dementia"}]},
        {"name": "aspiration", "risk_factors": [{"condition": "age >= 75"}, {"condition": "dysphagai"}]},
    ]
    with pytest.raises(ValueError) as exc:
        validate_complication_risk_factors("stroke", complications)
    message = str(exc.value)
    assert message.startswith("stroke.yaml: ")
    assert "complications[1].risk_factors[1].condition" in message and "'dysphagai'" in message
    assert "complications[0]" not in message


def test_unknown_risk_factor_names_the_given_source() -> None:
    with pytest.raises(ValueError, match=r"^custom\.yaml: complications\[0\]\.risk_factors\[0\]\.condition"):
        validate_complication_risk_factors(
            "x", [{"name": "c", "risk_factors": [{"condition": "nope"}]}], source="custom.yaml"
        )


def test_planned_names_are_accepted_at_load() -> None:
    validate_complication_risk_factors("x", [{"name": "c", "risk_factors": [{"condition": "sepsis"}]}])


def test_planned_report_counts_the_always_false_entries() -> None:
    """The checkpoint metric "always-False condition entries" of the complication risk factors."""
    report = planned_risk_factor_report()
    comparisons = {name for name in report if vocab._planned_comparison(name) is not None}
    assert set(report) - comparisons <= vocab.CONTEXT_CONDITIONS
    assert {name.split()[0] for name in comparisons} == vocab.PLANNED_COMPARISON_VARS
    assert (len(report), sum(report.values())) == (
        111,
        144,
    )  # 13 names (15 entries) are read from the stay since #4555, prior_icu_for_asthma from the record since #4676;
    # the two names of an arterial pH below 7.0 are one comparison since #5359 (same entries, one name fewer)
    assert report["sepsis"] >= 1
