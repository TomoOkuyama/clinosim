"""US Core MedicationDispense and medication adherence (Issue #4833).

Checks the dispense pass of the FHIR export on small synthetic bundles: which
prescriptions are dispensed, the shape US Core 9.0.0 (``us-core-medicationdispense``)
asks for, the fill dates (refills, pickup delay, snapshot and death limits),
the not-picked-up share, the patient-reported adherence extension and the
stable ids.
"""

from __future__ import annotations

import copy
import re

import pytest

from clinosim.modules.output.fhir_r4.medications.dispense import (
    ADHERENCE_EXTENSION_URL,
    build_medication_dispense_resources,
)

pytestmark = pytest.mark.unit

PROFILE_URL = "http://hl7.org/fhir/us/core/StructureDefinition/us-core-medicationdispense"
_SNAPSHOT = "2026-06-30"


def _pt(pid: str = "pt-1", birth: str = "1960-01-01") -> dict:
    return {"resourceType": "Patient", "id": pid, "birthDate": birth}


def _mr(
    rid: str = "rxopd-aaaaaaaaaaaa",
    pid: str = "pt-1",
    authored: str = "2026-01-10T10:00:00Z",
    days: int | None = 30,
    end: str | None = None,
    status: str = "active",
    prior: str | None = None,
    course: str = "continuous",
    dose: tuple[float, str] = (5.0, "mg"),
    timing: dict | None = None,
) -> dict:
    mr: dict = {
        "resourceType": "MedicationRequest",
        "id": rid,
        "identifier": [{"system": "urn:clinosim:identifier:medication-request-key", "value": f"ENC-{rid}-01"}],
        "status": status,
        "intent": "order",
        "medicationCodeableConcept": {
            "text": "Amlodipine",
            "coding": [{"system": "http://www.nlm.nih.gov/research/umls/rxnorm", "code": "197361", "display": "x"}],
        },
        "subject": {"reference": f"Patient/{pid}"},
        "encounter": {"reference": "Encounter/enc-1"},
        "authoredOn": authored,
        "courseOfTherapyType": {"coding": [{"code": course}]},
        "dispenseRequest": {"validityPeriod": {"start": authored}},
        "dosageInstruction": [
            {
                "text": f"{dose[0]:g}{dose[1]}",
                "timing": timing or {"repeat": {"frequency": 1, "period": 1, "periodUnit": "d"}},
                "doseAndRate": [
                    {
                        "doseQuantity": {
                            "value": dose[0],
                            "system": "http://unitsofmeasure.org",
                            "unit": dose[1],
                            "code": dose[1],
                        }
                    }
                ],
            }
        ],
    }
    if days is not None:
        mr["dispenseRequest"]["expectedSupplyDuration"] = {
            "value": days,
            "system": "http://unitsofmeasure.org",
            "unit": "d",
            "code": "d",
        }
    if end:
        mr["dispenseRequest"]["validityPeriod"]["end"] = end
    if prior:
        mr["priorPrescription"] = {"reference": f"MedicationRequest/{prior}"}
    return mr


def _build(resources: list[dict], **kw):
    entries = [{"resource": r} for r in resources]
    kw.setdefault("snapshot_date", _SNAPSHOT)
    return build_medication_dispense_resources(entries, country="US", **kw)


def _many(n: int, **mr_kw) -> list[dict]:
    """``n`` prescriptions of ``n`` different patients, so each fill is its own draw."""
    out: list[dict] = []
    for i in range(n):
        out.append(_pt(f"pt-{i}"))
        out.append(_mr(rid=f"rxopd-{i:012d}", pid=f"pt-{i}", **mr_kw))
    return out


def _first_fills(dispenses: list[dict]) -> list[dict]:
    return [d for d in dispenses if d["type"]["coding"][0]["code"] == "FF"]


def test_a_take_home_prescription_is_dispensed_with_the_us_core_shape():
    out = _build([_pt(), _mr()])
    fills = _first_fills(out)
    assert len(fills) == 1
    d = fills[0]
    assert d["resourceType"] == "MedicationDispense"
    assert d["meta"]["profile"] == [PROFILE_URL]
    assert d["status"] in ("completed", "cancelled")
    assert d["subject"] == {"reference": "Patient/pt-1"}
    assert d["authorizingPrescription"] == [{"reference": "MedicationRequest/rxopd-aaaaaaaaaaaa"}]
    assert d["medicationCodeableConcept"]["coding"][0]["code"] == "197361"
    assert d["context"] == {"reference": "Encounter/enc-1"}
    assert d["performer"][0]["actor"]["reference"].startswith("Organization/pharmacy-")
    assert d["type"]["coding"] == [
        {
            "system": "http://terminology.hl7.org/CodeSystem/v3-ActCode",
            "code": "FF",
            "display": "First Fill",
        }
    ]
    assert d["dosageInstruction"] == _mr()["dosageInstruction"]


def test_quantity_and_days_supply_follow_the_dosage_and_the_supply_duration():
    # 5 mg once a day for 30 days = 150 mg; twice a day = 300 mg.
    once = _first_fills(_build([_pt(), _mr()]))[0]
    assert once["daysSupply"] == {"value": 30, "system": "http://unitsofmeasure.org", "unit": "d", "code": "d"}
    assert once["quantity"]["value"] == 150
    assert (once["quantity"]["unit"], once["quantity"]["code"]) == ("mg", "mg")
    twice = _mr(timing={"repeat": {"frequency": 2, "period": 1, "periodUnit": "d"}})
    assert _first_fills(_build([_pt(), twice]))[0]["quantity"]["value"] == 300
    weekly = _mr(days=28, timing={"repeat": {"frequency": 1, "period": 1, "periodUnit": "wk"}})
    assert _first_fills(_build([_pt(), weekly]))[0]["quantity"]["value"] == 20


def test_quantity_is_left_out_when_the_dosage_gives_no_exact_amount():
    as_needed = _mr(timing={"repeat": {"frequency": 1, "frequencyMax": 2, "period": 1, "periodUnit": "d"}})
    d = _first_fills(_build([_pt(), as_needed]))[0]
    assert "quantity" not in d and d["daysSupply"]["value"] == 30
    open_ended = _first_fills(_build([_pt(), _mr(days=None)]))[0]
    assert "quantity" not in open_ended and "daysSupply" not in open_ended


def test_only_take_home_prescriptions_are_dispensed():
    inpatient_order = _mr(rid="mr-aaaaaaaaaaaa")
    assert _build([_pt(), inpatient_order]) == []


def test_jp_output_gets_no_dispense():
    entries = [{"resource": _pt()}, {"resource": _mr()}]
    assert build_medication_dispense_resources(entries, country="JP", snapshot_date=_SNAPSHOT) == []


def test_handover_is_after_the_prescription_and_not_after_the_snapshot_end():
    for d in _build(_many(200, authored="2026-06-29T23:00:00Z")):
        if d["status"] == "completed":
            assert d["whenHandedOver"] >= "2026-06-29T23:00:00Z"
            assert d["whenHandedOver"] <= f"{_SNAPSHOT}T23:59:59Z"
            assert d["whenPrepared"] <= d["whenHandedOver"]


def test_a_cancelled_dispense_is_not_handed_over_and_says_why():
    cancelled = [d for d in _build(_many(300)) if d["status"] == "cancelled"]
    assert cancelled
    for d in cancelled:
        assert "whenHandedOver" not in d
        assert d["statusReasonCodeableConcept"]["text"]


def test_the_not_picked_up_share_of_new_starts_follows_the_source_rate():
    # The rate is about a new prescription, so it is read over the first fills; a refill has its own, lower rate.
    fills = _first_fills(_build(_many(600)))
    share = sum(d["status"] == "cancelled" for d in fills) / len(fills)
    assert 0.22 < share < 0.34  # 28 % of new prescriptions are never filled (Fischer 2010)


def test_a_child_fills_more_often_than_an_adult():
    adults = _many(600)
    children = [{**r, "birthDate": "2018-01-01"} if r["resourceType"] == "Patient" else r for r in adults]
    a = sum(d["status"] == "cancelled" for d in _build(adults))
    c = sum(d["status"] == "cancelled" for d in _build(children))
    assert c < a


def test_a_chronic_prescription_is_refilled_without_a_renewal():
    """Issue #5288: the fills of a past prescription do not wait for the visit that renews it."""
    out = _build([_pt(), _mr()])  # no validity period: nothing has renewed it
    refills = [d for d in out if d["type"]["coding"][0]["code"] == "RF"]
    assert refills
    for d in refills:
        assert d["whenPrepared"][:10] > "2026-01-10"
        assert d["whenPrepared"][:10] <= _SNAPSHOT


def test_a_prescription_of_one_course_is_not_refilled():
    out = _build([_pt(), _mr(course="acute")])
    assert [d["type"]["coding"][0]["code"] for d in out] == ["FF"]


def test_refills_fall_between_the_prescription_and_its_renewal():
    mr = _mr(status="completed", end="2026-04-20")  # 100 days after 2026-01-10, 30-day supply
    out = _build([_pt(), mr])
    refills = [d for d in out if d["type"]["coding"][0]["code"] == "RF"]
    assert 1 <= len(refills) <= 3
    for d in out:
        assert d["authorizingPrescription"] == [{"reference": "MedicationRequest/rxopd-aaaaaaaaaaaa"}]
        if "whenHandedOver" in d:
            assert d["whenHandedOver"][:10] < "2026-04-20"
    assert len({d["id"] for d in out}) == len(out)
    # a refill carries no encounter: it happens at the pharmacy, not in a visit
    assert all("context" not in d for d in refills)


def test_no_refill_when_the_supply_ran_out_at_the_end_of_the_prescription():
    mr = _mr(status="completed", end="2026-02-09")  # 30 days after the issue date
    assert [d for d in _build([_pt(), mr]) if d["type"]["coding"][0]["code"] == "RF"] == []


def test_an_acute_course_has_no_refill():
    mr = _mr(status="completed", end="2026-04-20", course="acute")
    assert [d for d in _build([_pt(), mr]) if d["type"]["coding"][0]["code"] == "RF"] == []


def test_nothing_is_dispensed_after_the_snapshot_or_after_death():
    mr = _mr(authored="2026-06-01T10:00:00Z", status="active")
    assert all(d.get("whenHandedOver", "")[:10] <= _SNAPSHOT for d in _build([_pt(), mr]))
    long_run = _mr(status="completed", end="2026-12-01")
    assert all(d.get("whenHandedOver", "")[:10] <= _SNAPSHOT for d in _build([_pt(), long_run]))
    dead = _build([_pt(), long_run], death_date="2026-03-05")
    assert all(d.get("whenHandedOver", "")[:10] < "2026-03-05" for d in dead)


def test_ids_and_fills_are_stable_and_independent_of_other_resources():
    base = _build([_pt(), _mr()])
    again = _build(copy.deepcopy([_pt(), _mr()]))
    assert base == again
    extra = _build([_pt(), _mr(rid="rxopd-bbbbbbbbbbbb"), _mr()])
    mine = [d for d in extra if d["authorizingPrescription"][0]["reference"].endswith("aaaaaaaaaaaa")]
    assert mine == base
    assert all(re.fullmatch(r"mdsp-[0-9a-f]{12}", d["id"]) for d in base)


def test_the_pharmacy_is_one_per_pt():
    mr = _mr(status="completed", end="2026-04-20")
    refs = {d["performer"][0]["actor"]["reference"] for d in _build([_pt(), mr])}
    assert len(refs) == 1


def test_a_renewed_prescription_carries_the_patient_reported_adherence():
    mr = _mr(status="completed", end="2026-04-20")
    entries = [{"resource": _pt()}, {"resource": mr}]
    out = build_medication_dispense_resources(entries, country="US", snapshot_date=_SNAPSHOT)
    ext = [e for e in mr["extension"] if e["url"] == ADHERENCE_EXTENSION_URL]
    assert len(ext) == 1
    subs = {s["url"]: s for s in ext[0]["extension"]}
    assert set(subs) == {"medicationAdherence", "dateAsserted", "informationSource"}
    coding = subs["medicationAdherence"]["valueCodeableConcept"]["coding"][0]
    assert coding["system"] == "http://snomed.info/sct"
    assert coding["code"] in {"182884001", "400978007", "715036001"}
    assert subs["dateAsserted"]["valueDateTime"] == "2026-04-20"
    picked = any(d["status"] == "completed" for d in out)
    assert (coding["code"] == "715036001") == (not picked)


def test_adherence_follows_the_fills_that_were_picked_up():
    from clinosim.modules.output.fhir_r4.medications.dispense import adherence_code

    # all fills picked up on time: good; most days covered but under 80 %: poor; none picked up: does not take.
    assert adherence_code(covered_days=100, period_days=100, picked_up=4) == "182884001"
    assert adherence_code(covered_days=80, period_days=100, picked_up=3) == "182884001"
    assert adherence_code(covered_days=79, period_days=100, picked_up=3) == "400978007"
    assert adherence_code(covered_days=0, period_days=100, picked_up=0) == "715036001"


def test_a_prescription_not_renewed_gets_no_adherence_statement():
    mr = _mr(status="active")
    build_medication_dispense_resources([{"resource": _pt()}, {"resource": mr}], country="US", snapshot_date=_SNAPSHOT)
    assert "extension" not in mr
    ran_out = _mr(status="completed", end="2026-02-09")
    build_medication_dispense_resources(
        [{"resource": _pt()}, {"resource": ran_out}], country="US", snapshot_date=_SNAPSHOT
    )
    assert "extension" not in ran_out


def _record_with_discharge_prescription() -> dict:
    from tests.unit.output.test_us_core_provenance_4828 import _bundle_record

    record = _bundle_record()
    record["discharge_prescription"] = {
        "issue_datetime": "2026-01-20T10:00:00",
        "prescriber_id": "DR-IM-001",
        "items": [
            {"drug_name": "Amlodipine", "dose": "5mg", "route": "PO", "frequency": "daily", "duration_days": 30},
            {"drug_name": "Atorvastatin", "dose": "10mg", "route": "PO", "frequency": "daily", "duration_days": 30},
        ],
    }
    return record


def test_the_bundle_of_a_us_record_carries_resolving_dispenses_and_a_jp_bundle_none():
    from clinosim.modules.output.fhir_r4 import _build_bundle
    from tests.unit.output.test_us_core_provenance_4828 import _ROSTER

    us = _build_bundle(_record_with_discharge_prescription(), "US", roster_map=_ROSTER, snapshot_date=_SNAPSHOT)
    resources = [e["resource"] for e in us["entry"]]
    present = {f"{r['resourceType']}/{r['id']}" for r in resources}
    dispenses = [r for r in resources if r["resourceType"] == "MedicationDispense"]
    assert len(_first_fills(dispenses)) == 2
    for r in dispenses:
        assert r["authorizingPrescription"][0]["reference"] in present
        assert r["performer"][0]["actor"]["reference"].startswith("Organization/pharmacy-")
    # the inpatient order of the record is an administration source, never a dispense
    assert not any(r["authorizingPrescription"][0]["reference"].startswith("MedicationRequest/mr-") for r in dispenses)
    jp = _build_bundle(_record_with_discharge_prescription(), "JP", roster_map=_ROSTER, snapshot_date=_SNAPSHOT)
    assert not [e for e in jp["entry"] if e["resource"]["resourceType"] == "MedicationDispense"]


def test_the_facility_master_lists_the_pharmacies_for_us_only():
    from clinosim.modules.output.fhir_r4.encounters.facility import _build_facility_bundle

    hospital = {"wards": {}, "resource_capacity": {"inpatient_beds": 100}}
    us = {e["resource"]["id"] for e in _build_facility_bundle(hospital, "US")["entry"]}
    jp = {e["resource"]["id"] for e in _build_facility_bundle(hospital, "JP")["entry"]}
    assert {i for i in us if i.startswith("pharmacy-")}
    assert not {i for i in jp if i.startswith("pharmacy-")}
