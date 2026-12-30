"""Vital-sign Observation ids come from stable facts, never from list position (#4347)."""

from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from clinosim.modules.output.fhir_r4.lib.inline_bb import _bb_vitals
from clinosim.modules.output.fhir_r4.procedures.nursing import _bb_nursing_observations

pytestmark = pytest.mark.unit

_FHIR_ID = re.compile(r"^[A-Za-z0-9\-.]{1,64}$")


def _vs(ts: str, **kw: object) -> dict:
    base: dict = {
        "recorded_datetime": ts,
        "heart_rate": 80,
        "systolic_bp": 120,
        "diastolic_bp": 76,
        "temperature_celsius": 36.8,
        "pain_score": 2,
        "consciousness_level": "A",
        "on_supplemental_oxygen": True,
        "oxygen_flow_rate_lpm": 2.0,
        "gcs_score": 15,
        "news2_score": 1,
        "measured_by": "N1",
    }
    base.update(kw)
    return base


def _ctx(vital_signs: list[dict], encounter_id: str = "ENC-1") -> SimpleNamespace:
    return SimpleNamespace(
        record={
            "vital_signs": vital_signs,
            "encounters": [{"encounter_id": encounter_id, "encounter_type": "inpatient", "primary_nurse_id": "N1"}],
        },
        country="US",
        roster_map={},
        hospital_config={},
        patient_data={"patient_id": "P1"},
        patient_id="P1",
        primary_enc_id=encounter_id,
    )


def _ids_by_time(vital_signs: list[dict]) -> dict[tuple[str, str], str]:
    """``(timestamp, identifier key suffix)`` -> Observation id, over both emitters."""
    ctx = _ctx(vital_signs)
    out: dict[tuple[str, str], str] = {}
    for r in _bb_vitals(ctx) + _bb_nursing_observations(ctx):
        key = r["identifier"][0]["value"]
        stamp = re.search(r"\d{8}T\d{6}", key)
        assert stamp, key
        suffix = key.split(stamp.group(0) + "-", 1)[1]
        assert (stamp.group(0), suffix) not in out, "duplicate key"
        out[(stamp.group(0), suffix)] = r["id"]
    return out


def test_inserting_or_removing_a_measurement_keeps_the_other_ids() -> None:
    a, b, c = _vs("2026-05-01T08:00:00"), _vs("2026-05-01T12:00:00"), _vs("2026-05-01T20:00:00")
    base = _ids_by_time([a, c])
    inserted = _ids_by_time([a, b, c])
    assert base and set(base) < set(inserted)
    assert all(inserted[k] == v for k, v in base.items())
    assert _ids_by_time([b, c]) == {k: v for k, v in inserted.items() if k[0] != "20260501T080000"}


def test_same_set_gets_the_same_ids_whatever_its_position() -> None:
    a, b = _vs("2026-05-01T08:00:00"), _vs("2026-05-01T12:00:00")
    assert _ids_by_time([a, b]) == _ids_by_time([b, a])


def test_twin_sets_at_one_time_get_distinct_ids_independent_of_earlier_sets() -> None:
    twin1, twin2 = _vs("2026-05-01T12:00:00"), _vs("2026-05-01T12:00:00", heart_rate=90)
    earlier = _vs("2026-05-01T08:00:00")
    ctx = _ctx([twin1, twin2])
    ids = [r["id"] for r in _bb_vitals(ctx) + _bb_nursing_observations(ctx)]
    assert len(ids) == len(set(ids))
    with_earlier = _ctx([earlier, twin1, twin2])
    later_ids = {r["id"] for r in _bb_vitals(with_earlier) + _bb_nursing_observations(with_earlier)}
    assert set(ids) <= later_ids


def test_all_ids_are_unique_and_in_the_fhir_id_grammar() -> None:
    sets = [_vs(f"2026-05-01T{h:02d}:00:00") for h in range(6, 22, 4)] + [
        _vs("2026-05-01T06:00:00", data_source="ed_triage")
    ]
    ctx = _ctx(sets)
    ids = [r["id"] for r in _bb_vitals(ctx) + _bb_nursing_observations(ctx)]
    assert len(ids) == len(set(ids))
    assert all(_FHIR_ID.match(i) for i in ids)
