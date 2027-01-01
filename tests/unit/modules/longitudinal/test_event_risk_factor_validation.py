"""A wrong ``risk_factors`` line of an event stops the load (``docs/design-guides/decision-points-spec.md``
section 3, Issue #5361). A line that is silently without effect would leave an authored risk factor out."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from clinosim.modules.longitudinal.loader import AttributeSpec, _check_latents_read
from clinosim.modules.longitudinal.patterns.ar1 import AR1Spec
from clinosim.modules.longitudinal.patterns.event import EventSpec, latent_of

pytestmark = pytest.mark.unit


def _spec(risk_factors: list[dict]) -> EventSpec:
    return EventSpec(event_name="x", emits_icd="E11.21", base_annual_rate=0.1, risk_factors=risk_factors)


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ({"condition": "hba1c > 9.0"}, "takes 'multiplier'"),
        ({"condition": "hba1c != 9.0", "multiplier": 3.0}, "is not a condition chronic_onset evaluates"),
        ({"condition": "hba1c >", "multiplier": 3.0}, "is not a condition chronic_onset evaluates"),
        ({"condition": "no_such_condition", "multiplier": 3.0}, "is not a condition chronic_onset evaluates"),
        ({"condition": "sepsis", "multiplier": 3.0}, "is not evaluated yet"),
        ({"condition": "hba1c > 9.0", "facture": 3.0}, "Extra inputs"),
        ({"condition": "hba1c > 9.0", "multiplier": -1.0}, "greater than or equal to 0"),
        ({"by": "occupation", "multipliers": {"construction": 2.0}}, "the attribute has no table by sex"),
        ({"by": "alcohol_use", "multipliers": {"binge": 2.0}}, "are not levels of 'alcohol_use'"),
        (
            {"condition": "diabetes", "multiplier": 2.0, "keeps_overall_rate": True},
            "'keeps_overall_rate' is read on a 'by' line only",
        ),
    ],
)
def test_a_wrong_line_stops_the_load(entry: dict, message: str) -> None:
    with pytest.raises((ValidationError, ValueError), match="risk_factors") as caught:
        _spec([entry])
    assert message in str(caught.value)


def test_a_condition_that_is_not_evaluated_names_the_event_and_the_line() -> None:
    with pytest.raises(ValueError, match=r"longitudinal event x: risk_factors\[1\]: condition 'no_such'"):
        _spec([{"condition": "diabetes", "multiplier": 2.0}, {"condition": "no_such", "multiplier": 2.0}])


def test_a_well_formed_list_is_kept_in_the_order_written() -> None:
    spec = _spec([{"condition": "hba1c > 9.0", "multiplier": 3.0}, {"condition": "diabetes", "multiplier": 2.0}])
    assert [entry.condition for entry in spec.risk_factors] == ["hba1c > 9.0", "diabetes"]
    assert spec.latents_read() == {"hba1c"}


def test_a_name_of_the_person_vocabulary_is_not_read_as_a_latent() -> None:
    assert latent_of("age >= 75") is None
    assert latent_of("diabetes") is None
    assert latent_of("sbp <= 140.0") == "sbp"


def _attribute(attribute_id: str, pattern: str, body: object) -> AttributeSpec:
    return AttributeSpec(attribute_id=attribute_id, pattern=pattern, body=body)


def test_a_comparison_on_a_latent_no_attribute_produces_stops_the_load() -> None:
    hba1c = AR1Spec(
        latent_name="hba1c",
        phi=0.5,
        sigma=0.1,
        mean_reversion_target=7.0,
        clamp=[4.0, 15.0],
        initial_mu=2.0,
        initial_sigma=0.1,
        initial_clamp=[4.0, 15.0],
    )
    specs = {
        "hba1c": _attribute("hba1c", "ar1", hba1c),
        "good": _attribute("good", "event", _spec([{"condition": "hba1c > 9.0", "multiplier": 3.0}])),
    }
    _check_latents_read(specs)
    specs["typo"] = _attribute("typo", "event", _spec([{"condition": "hba1 > 9.0", "multiplier": 3.0}]))
    with pytest.raises(ValueError, match=r"risk_factors compares \['hba1'\], not a latent"):
        _check_latents_read(specs)
