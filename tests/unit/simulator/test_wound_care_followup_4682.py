"""The wound-check / suture-removal visit after a sutured laceration (Issue #4682)."""

from __future__ import annotations

import re
import zlib
from datetime import datetime
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim.locale.clinic_calendar import clinic_visit_day
from clinosim.modules.encounter.protocol import load_encounter_condition, scheduled_after
from clinosim.simulator.emergency import ed_diagnosis_variant
from clinosim.simulator.phases import _wound_followup as wf

pytestmark = pytest.mark.unit

_SPEC = load_encounter_condition("minor_laceration")
_ED_DAY = datetime(2024, 3, 12, 14, 0)  # a Tuesday


def _always(monkeypatch: pytest.MonkeyPatch, attendance: float = 1.0) -> None:
    rule = scheduled_after(wf.WOUND_CARE_PROTOCOL).model_copy(update={"attendance": attendance})
    monkeypatch.setattr(wf, "scheduled_after", lambda _cid: rule)


def _ctx(country: str = "US") -> SimpleNamespace:
    return SimpleNamespace(master_seed=42, config=SimpleNamespace(country=country))


def _ed_visit(enc_id: str, *closures: str, day: datetime = _ED_DAY) -> SimpleNamespace:
    orders = [
        SimpleNamespace(encounter_id=enc_id, order_id=f"{enc_id}-x{i}", display_name=n) for i, n in enumerate(closures)
    ]
    return SimpleNamespace(
        patient=SimpleNamespace(patient_id="P1"),
        encounters=[SimpleNamespace(encounter_id=enc_id, admission_datetime=day)],
        orders=orders,
    )


def _rng(key: str) -> np.random.Generator:
    return np.random.default_rng(zlib.crc32(key.encode()))


def _site(enc_id: str) -> str:
    variant = ed_diagnosis_variant(_SPEC, enc_id)
    return str(variant["site"]) if variant else ""


def _ids(face: bool, n: int) -> list[str]:
    found = [i for i in (f"ENC-{k}" for k in range(4000)) if (_site(i) == "face") is face]
    return found[:n]


def test_face_suture_returns_on_day_five(monkeypatch: pytest.MonkeyPatch) -> None:
    _always(monkeypatch)
    for enc_id in _ids(True, 25):
        item = wf.schedule_wound_followup(_ed_visit(enc_id, "Suture closure"), _SPEC, _ctx(), _rng(enc_id))
        assert item is not None and item.visit_datetime.date() == clinic_visit_day(
            _ED_DAY.date().replace(day=17), "US", keep_year=False
        )
        assert item.closures == ("Suture closure",) and item.person_id == "P1" and item.ed_encounter_id == enc_id


def test_other_site_staples_return_between_days_seven_and_ten(monkeypatch: pytest.MonkeyPatch) -> None:
    _always(monkeypatch)
    gaps = set()
    for enc_id in _ids(False, 200):
        item = wf.schedule_wound_followup(_ed_visit(enc_id, "Skin staples"), _SPEC, _ctx(), _rng(enc_id))
        assert item is not None
        advised = [
            d
            for d in range(7, 11)
            if clinic_visit_day(_ED_DAY.date().replace(day=12 + d), "US", keep_year=False) == item.visit_datetime.date()
        ]
        assert advised, item
        gaps.add(advised[0])
    assert gaps == {7, 8, 9, 10}  # the day is drawn from the advised range


def test_visit_is_held_on_a_clinic_day(monkeypatch: pytest.MonkeyPatch) -> None:
    _always(monkeypatch)
    for enc_id in _ids(True, 25):
        item = wf.schedule_wound_followup(_ed_visit(enc_id, "Suture closure"), _SPEC, _ctx("JP"), _rng(enc_id))
        assert (
            item is not None
            and clinic_visit_day(item.visit_datetime.date(), "JP", keep_year=False) == item.visit_datetime.date()
        )


def test_adhesive_or_no_closure_schedules_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    _always(monkeypatch)
    enc_id = _ids(False, 1)[0]
    assert wf.schedule_wound_followup(_ed_visit(enc_id, "Tissue adhesive (glue)"), _SPEC, _ctx(), _rng(enc_id)) is None
    assert (
        wf.schedule_wound_followup(
            _ed_visit(enc_id, "Wound irrigation with normal saline"), _SPEC, _ctx(), _rng(enc_id)
        )
        is None
    )
    assert wf.schedule_wound_followup(_ed_visit(enc_id), _SPEC, _ctx(), _rng(enc_id)) is None


def test_adhesive_with_suture_still_returns_for_the_suture(monkeypatch: pytest.MonkeyPatch) -> None:
    _always(monkeypatch)
    item = wf.schedule_wound_followup(
        _ed_visit(_ids(False, 1)[0], "Tissue adhesive (glue)", "Suture closure"), _SPEC, _ctx(), _rng("a")
    )
    assert item is not None and item.closures == ("Suture closure",)


def test_other_protocol_schedules_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    _always(monkeypatch)
    other = load_encounter_condition("viral_uri")
    assert wf.schedule_wound_followup(_ed_visit("ENC-1", "Suture closure"), other, _ctx(), _rng("a")) is None


def test_attendance_is_a_share_drawn_from_the_slot_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = _ids(False, 600)
    _always(monkeypatch, 0.0)
    assert all(wf.schedule_wound_followup(_ed_visit(i, "Suture closure"), _SPEC, _ctx(), _rng(i)) is None for i in ids)
    _always(monkeypatch, 0.7)
    first = [wf.schedule_wound_followup(_ed_visit(i, "Suture closure"), _SPEC, _ctx(), _rng(i)) for i in ids]
    assert first == [wf.schedule_wound_followup(_ed_visit(i, "Suture closure"), _SPEC, _ctx(), _rng(i)) for i in ids]
    share = sum(x is not None for x in first) / len(ids)
    assert 0.62 < share < 0.78


def test_reason_follows_the_closures_ordered() -> None:
    assert wf._visit_reason(wf.WOUND_CARE_PROTOCOL, ("Suture closure",)) == {
        "en": "Wound check and suture removal",
        "ja": "創部の確認・抜糸",
    }
    assert wf._visit_reason(wf.WOUND_CARE_PROTOCOL, ("Skin staples",))["en"] == "Wound check and staple removal"
    both = wf._visit_reason(wf.WOUND_CARE_PROTOCOL, ("Suture closure", "Skin staples"))
    assert both == {"en": "Wound check and suture removal and staple removal", "ja": "創部の確認・抜糸・抜鉤"}


def _dispatch_ctx(*, in_population: bool, admitted: bool) -> tuple[SimpleNamespace, list]:
    person = SimpleNamespace(is_in_population_at=lambda _d: in_population)
    records: list = []
    ctx = SimpleNamespace(
        population=SimpleNamespace(get_person=lambda _pid: person),
        inpatient_stays=SimpleNamespace(active_at=lambda *_a: object() if admitted else None),
        patient_records=records,
        patient_cache={},
        master_seed=42,
        demo=None,
        roster=None,
        hospital_ops=None,
        visit_day_spans={},
        config=SimpleNamespace(country="US"),
    )
    return ctx, records


@pytest.mark.parametrize(("in_population", "admitted"), [(False, False), (True, True)])
def test_no_visit_after_death_or_during_a_stay(
    monkeypatch: pytest.MonkeyPatch, in_population: bool, admitted: bool
) -> None:
    ctx, records = _dispatch_ctx(in_population=in_population, admitted=admitted)
    simulated: list = []
    monkeypatch.setattr(wf, "_simulate_outpatient_visit", lambda *a, **k: simulated.append(1))
    wf.dispatch_wound_followup(wf.WoundFollowup("P1", "ENC-1", ("Suture closure",), datetime(2024, 3, 19, 10, 5)), ctx)
    assert simulated == [] and records == []


def test_dispatch_simulates_a_wound_care_outpatient_visit(monkeypatch: pytest.MonkeyPatch) -> None:
    ctx, records = _dispatch_ctx(in_population=True, admitted=False)
    seen: dict = {}

    def fake_visit(patient, visit_type, when, roster, rng, **kw):
        seen.update(visit_type=visit_type, when=when, **kw)
        return SimpleNamespace(encounters=[SimpleNamespace(discharge_datetime=None)])

    monkeypatch.setattr(wf, "_simulate_outpatient_visit", fake_visit)
    monkeypatch.setattr(wf, "_activate_cached_person", lambda *a, **k: SimpleNamespace(age=30, sex="male", bmi=25.0))
    monkeypatch.setattr(wf, "resolve_outpatient_department", lambda *a: "internal_medicine")
    wf.dispatch_wound_followup(wf.WoundFollowup("P1", "ENC-1", ("Skin staples",), datetime(2024, 3, 19, 10, 5)), ctx)
    assert seen["visit_type"] == "wound_care_followup" and seen["chronic_code"] == "wound_care_followup"
    assert seen["followup_spec"]["visit_reason"]["en"] == "Wound check and staple removal"
    assert len(records) == 1


def test_advised_days_match_the_advice_text() -> None:
    """``return_days`` and the English advice state one interval."""
    for entry in _SPEC["follow_up_by_closure"]:
        days = entry.get("return_days")
        numbers = [int(n) for n in re.findall(r"\d+", entry["en"])]
        if days:
            assert numbers == sorted({days[0], days[1]}), entry
        else:
            assert "removal in" not in entry["en"].replace("no removal", ""), entry


def test_every_removable_closure_has_an_advised_return() -> None:
    rule = scheduled_after(wf.WOUND_CARE_PROTOCOL)
    assert rule.source_protocol == "minor_laceration"
    for closure in rule.removal_by_closure:
        entries = [e for e in _SPEC["follow_up_by_closure"] if closure in e["treatments"]]
        assert entries and all(e.get("return_days") for e in entries), closure


# Issue #4697: the dressing-check visit after a minor burn.
_BURN = load_encounter_condition("minor_burn")


def _burn_visit(enc_id: str) -> SimpleNamespace:
    return _ed_visit(enc_id, "Non-adherent dressing")


def test_burn_advice_text_and_number_agree() -> None:
    assert _BURN["follow_up_return_days"] == [2, 3]
    assert "2-3 days" in _BURN["follow_up"]["en"] and "2〜3日" in _BURN["follow_up"]["ja"]


def test_burn_return_is_drawn_from_two_to_three_days_on_a_clinic_day() -> None:
    gaps = set()
    for i in range(400):
        enc_id = f"ENC-{i}"
        item = wf.schedule_wound_followup(_burn_visit(enc_id), _BURN, _ctx(), _rng(enc_id))
        if item is None:
            continue
        assert item.protocol == wf.BURN_DRESSING_PROTOCOL and item.closures == ()
        gaps.update(
            d
            for d in (2, 3)
            if clinic_visit_day(_ED_DAY.date().replace(day=12 + d), "US", keep_year=False) == item.visit_datetime.date()
        )
    assert gaps == {2, 3}


def test_burn_attendance_is_the_stated_share() -> None:
    rule = scheduled_after(wf.BURN_DRESSING_PROTOCOL)
    ids = [f"ENC-{i}" for i in range(1000)]
    got = [wf.schedule_wound_followup(_burn_visit(i), _BURN, _ctx(), _rng(i)) is not None for i in ids]
    assert abs(sum(got) / len(ids) - rule.attendance) < 0.06


def test_burn_reason_and_diagnosis_name_a_dressing_check_not_suture_removal() -> None:
    reason = wf._visit_reason(wf.BURN_DRESSING_PROTOCOL, ())
    assert reason == {"en": "Burn dressing check", "ja": "熱傷部の確認・被覆材交換"}
    assert load_encounter_condition(wf.BURN_DRESSING_PROTOCOL)["icd10_code"] == "Z48.00"


def test_laceration_protocol_does_not_use_the_burn_rule() -> None:
    assert scheduled_after(wf.WOUND_CARE_PROTOCOL).source_protocol == "minor_laceration"
    assert "treatment" not in load_encounter_condition(wf.WOUND_CARE_PROTOCOL) or not load_encounter_condition(
        wf.WOUND_CARE_PROTOCOL
    ).get("treatment")
