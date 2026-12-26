"""Issue #4764: a stroke after an earlier stroke is recorded and written as a recurrence."""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

import pytest

from clinosim.modules.document.narrative._hospital_course import previous_stroke_name, stroke_recurrence_sentence
from clinosim.simulator.helpers import note_prior_stroke, prior_stroke_of

pytestmark = pytest.mark.unit

_PRIOR = {"code": "I63.9", "admission_date": "2026-04-02", "discharge_date": "2026-04-08"}


def _person(*stays: str, chronic: tuple[str, ...] = ()) -> SimpleNamespace:
    history = [
        SimpleNamespace(
            disease_id=disease,
            admission_date=date(2026, 4, 2),
            discharge_date=date(2026, 4, 8),
            discharge_diagnoses=["I63.9"],
        )
        for disease in stays
    ]
    return SimpleNamespace(hospitalization_history=history, chronic_conditions=list(chronic))


@pytest.mark.parametrize("earlier", ["cerebral_infarction", "hemorrhagic_stroke"])
def test_an_earlier_stroke_stay_is_recorded(earlier: str) -> None:
    assert prior_stroke_of(_person(earlier), "cerebral_infarction", date(2026, 4, 24)) == _PRIOR


def test_a_sequela_without_a_stay_has_no_dates() -> None:
    person = _person(chronic=("I10", "I69.3"))
    assert prior_stroke_of(person, "cerebral_infarction", date(2026, 4, 24)) == {"code": "I69.3"}


def test_a_first_stroke_and_another_disease_record_nothing() -> None:
    assert prior_stroke_of(_person("bacterial_pneumonia"), "cerebral_infarction", date(2026, 4, 24)) == {}
    assert prior_stroke_of(_person("cerebral_infarction"), "bacterial_pneumonia", date(2026, 4, 24)) == {}


@pytest.mark.parametrize(("disease", "expected"), [("cerebral_infarction", _PRIOR), ("bacterial_pneumonia", None)])
def test_the_record_keeps_the_earlier_stroke(disease: str, expected: dict[str, str] | None) -> None:
    admitted = SimpleNamespace(admission_datetime=datetime(2026, 4, 24, 14, 38))
    record = SimpleNamespace(encounters=[admitted], extensions={})
    note_prior_stroke(_person("cerebral_infarction"), disease, record)
    assert record.extensions.get("prior_stroke") == expected


def _ctx(prior: dict[str, str], lang: str) -> SimpleNamespace:
    return SimpleNamespace(prior_stroke=prior, target_lang=lang, locale="JP" if lang == "ja" else "US", patient=None)


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_the_sentence_names_the_earlier_stay(lang: str) -> None:
    ctx = _ctx(_PRIOR, lang)
    sentence, fact = stroke_recurrence_sentence(ctx)
    assert fact == "ctx.prior_stroke"
    assert previous_stroke_name(ctx) in sentence
    assert "2026-04-02" in sentence and "2026-04-08" in sentence


def test_no_sentence_without_an_earlier_stroke() -> None:
    assert stroke_recurrence_sentence(_ctx({}, "en")) == ("", "")
    assert stroke_recurrence_sentence(_ctx({"code": "I69.3"}, "en"))[0] == (
        "Recurrent stroke: the patient has had a stroke before."
    )
