"""A JP newborn's kana is the reading of its own name (Issue #3017).

The newborn inherited the mother's whole phonetic, so a baby 佐藤 絹子 was
read サトウ ヨシコ (the mother 佐藤 芳子). The family reading is the
mother's; the given reading comes from the name-pool entry sampled for the
newborn.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

import pytest

from clinosim import determinism
from clinosim.modules.population.person_identity import load_name_data
from clinosim.simulator.perinatal import _build_newborn_patient
from clinosim.simulator.snapshot_view import view_records_at
from clinosim.types.patient import PatientProfile, PersonName
from tests.factories.records import build_record

pytestmark = pytest.mark.unit

_BORN = date(2025, 4, 1)


def _mother(n: int) -> PatientProfile:
    return PatientProfile(
        patient_id=f"POP-{n:06d}",
        name=PersonName(family_name="佐藤", given_name="芳子", phonetic="サトウ ヨシコ"),
        sex="F",
        age=30,
        date_of_birth=date(1995, 1, 1),
    )


def _kana_of_given() -> dict[tuple[str, str], set[str]]:
    data = load_name_data("JP")
    out: dict[tuple[str, str], set[str]] = {}
    for sex, key in (("M", "given_names_male"), ("F", "given_names_female")):
        for entry in data.get(key) or []:
            out.setdefault((sex, entry["kanji"]), set()).add(entry["kana"])
    return out


@pytest.mark.parametrize("sex", ["M", "F"])
def test_a_newborns_kana_given_name_matches_its_kanji_given_name(sex: str) -> None:
    readings = _kana_of_given()
    for n in range(40):
        baby = _build_newborn_patient(
            _mother(n),
            _BORN,
            sex,
            country="JP",
            rng=determinism.default_rng(0),
        )
        assert baby.name is not None and baby.name.given_name
        family, given = (baby.name.phonetic or "").split(" ")
        assert family == "サトウ"
        assert given in readings[(sex, baby.name.given_name)], (baby.name.given_name, given)


def test_an_unnamed_newborn_carries_only_the_family_reading() -> None:
    """The newborn is built named; the output view at an end date within the naming window shows it unnamed."""
    rec = build_record(
        patient=_build_newborn_patient(_mother(1), _BORN, "F", country="JP", rng=determinism.default_rng(0))
    )
    view_records_at([rec], datetime.combine(_BORN + timedelta(days=3), time(23, 59, 59)))
    assert rec.patient.name is not None and rec.patient.name.given_name == ""
    assert rec.patient.name.phonetic == "サトウ"


def test_the_kanji_given_name_is_unchanged_by_the_reading(monkeypatch: pytest.MonkeyPatch) -> None:
    # The reading comes from the same pool entry as the kanji, so the
    # sampled given name stays what it was.
    from clinosim.simulator import perinatal

    sampled: list[dict] = []
    real = perinatal._sample_newborn_given

    def _record(sex: str, country: str, rng) -> dict:
        sampled.append(real(sex, country, rng))
        return sampled[-1]

    monkeypatch.setattr(perinatal, "_sample_newborn_given", _record)
    baby = _build_newborn_patient(_mother(7), _BORN, "M", country="JP", rng=determinism.default_rng(0))
    assert baby.name is not None
    (entry,) = sampled
    assert baby.name.given_name == entry["kanji"]
    assert baby.name.phonetic == f"サトウ {entry['kana']}"
