"""Braden, Morse, Barthel, intake, urine and output Observation ids never come from list position (#4389)."""

from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from clinosim.modules.output.fhir_r4.procedures.nursing import _bb_nursing_observations

pytestmark = pytest.mark.unit

_FHIR_ID = re.compile(r"^[A-Za-z0-9\-.]{1,64}$")
_DAYS = ["2026-05-01", "2026-05-02", "2026-05-03"]


def _nra(day: str, **kw: object) -> dict:
    base: dict = {
        "date": day,
        "braden_total": 18,
        "braden_sensory": 3,
        "braden_moisture": 3,
        "braden_activity": 3,
        "braden_mobility": 3,
        "braden_nutrition": 3,
        "braden_friction": 3,
        "morse_total": 25,
        "fall_risk_level": "moderate",
    }
    base.update(kw)
    return base


def _io(day: str, **kw: object) -> dict:
    base: dict = {
        "date": day,
        "intake_iv_ml": 1000,
        "intake_oral_ml": 500,
        "intake_other_ml": 0,
        "output_urine_ml": 1200,
        "output_drain_ml": 50,
        "output_other_ml": 0,
    }
    base.update(kw)
    return base


def _adl(day: str, **kw: object) -> dict:
    base: dict = {"date": day, "barthel_score": 60}
    base.update(kw)
    return base


def _ids(nra: list[dict], adl: list[dict], io: list[dict]) -> dict[str, str]:
    """Identifier key -> Observation id over the six families."""
    ctx = SimpleNamespace(
        record={
            "nursing_risk_assessments": nra,
            "adl_assessments": adl,
            "intake_output_records": io,
            "encounters": [{"encounter_id": "ENC-1", "encounter_type": "inpatient", "primary_nurse_id": "N1"}],
        },
        country="US",
        roster_map={},
        hospital_config={},
        patient_data={"patient_id": "P1"},
        patient_id="P1",
        primary_enc_id="ENC-1",
    )
    out: dict[str, str] = {}
    for r in _bb_nursing_observations(ctx):
        key = r["identifier"][0]["value"]
        assert key not in out, "duplicate key"
        assert _FHIR_ID.match(r["id"])
        out[key] = r["id"]
    return out


def _all(days: list[str]) -> dict[str, str]:
    return _ids([_nra(d) for d in days], [_adl(d) for d in days], [_io(d) for d in days])


def test_six_families_are_emitted_with_date_keys() -> None:
    ids = _all(_DAYS)
    assert len(ids) == 18
    assert all(re.match(r"ENC-1-2026050[123]-", k) for k in ids), sorted(ids)


def test_dropping_the_first_assessment_keeps_the_other_ids() -> None:
    full = _all(_DAYS)
    dropped = _all(_DAYS[1:])
    assert len(dropped) == 12
    assert all(full[k] == v for k, v in dropped.items())


def test_reordering_the_records_keeps_the_ids() -> None:
    assert _all(_DAYS) == _all(list(reversed(_DAYS)))


def test_two_records_of_one_day_are_told_apart_by_rank_not_position() -> None:
    day = _DAYS[0]
    early = _ids([_nra("2026-04-30"), _nra(day), _nra(day)], [], [])
    late = _ids([_nra(day), _nra(day)], [], [])
    assert len(late) == 4 and len(set(late.values())) == 4
    assert all(early[k] == v for k, v in late.items())
