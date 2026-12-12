"""US advance directives, preferences and portable medical orders: rates, agreement with the code status, dates."""

from __future__ import annotations

import base64
from datetime import date, datetime

import pytest

from clinosim.modules.code_status.engine import load_reference
from clinosim.modules.output.fhir_r4.conditions.advance_directive import (
    STANCES,
    DirectiveFacts,
    directive_facts_by_patient,
    load_advance_directives,
    plan_for_patient,
    record_stance_class,
)
from clinosim.modules.output.fhir_r4.conditions.advance_directive_resources import (
    _bb_advance_directives,
    _bb_portable_medical_orders,
    adi_document_id,
    plan_of,
)
from clinosim.modules.output.fhir_r4.lib.context import BundleContext

pytestmark = pytest.mark.unit

_TIERS = {t["key"]: t["snomed"] for t in load_reference()["tiers"]}
_FULL = _TIERS["full_code"]
_NOT_FULL = _TIERS["dnr"]


def _stay_of(
    pid: str = "POP-000001",
    *,
    age: int = 70,
    start: str = "2026-03-10T08:00:00",
    code_status: str = "",
    deceased: bool = False,
    airway_declined: bool = False,
    chronic: bool = True,
    enc_type: str = "inpatient",
    enc_id: str | None = None,
) -> dict:
    born = date(2026 - age, 1, 15).isoformat()
    return {
        "patient": {
            "patient_id": pid,
            "age": age,
            "date_of_birth": born,
            "name": {"display_name": "Pat Example"},
            "contact": {"emergency_contact_name": "Sam Example"},
            "chronic_conditions": [{"code": "I10"}] if chronic else [],
        },
        "encounters": [
            {
                "encounter_id": enc_id or f"ENC-{pid}-{start[:10]}",
                "encounter_type": enc_type,
                "admission_datetime": start,
                "discharge_datetime": "2026-03-14T10:00:00",
                "attending_physician_id": "DR-IM-001",
            }
        ],
        "code_status": code_status,
        "deceased": deceased,
        "airway_declined": airway_declined,
    }


def _ctx(record: dict, facts: DirectiveFacts | None = None, country: str = "US") -> BundleContext:
    patient = record["patient"]
    return BundleContext(
        record=record,
        country=country,
        roster_map={},
        hospital_config={},
        patient_data=patient,
        patient_id=patient["patient_id"],
        is_readmission=False,
        prior_encounter_id=None,
        primary_dx_code="",
        admit_dx_code="",
        admit_dx_system="",
        primary_enc_id=record["encounters"][0]["encounter_id"],
        patient_sex="F",
        snapshot_date="2026-06-30",
        directive_facts=facts,
    )


def _plan(record: dict):
    facts = DirectiveFacts()
    facts.add_record(record)
    return plan_for_patient(facts)


def test_table_loads_and_rates_are_probabilities():
    table = load_advance_directives()
    assert set(table.stances) == set(STANCES)
    assert all(0 <= p <= 1 for p in table.general_directive.completion_by_age.values())
    # The two sourced anchors: Yadav 2017 pooled 36.7 %, ill 38.2 % and healthy 32.7 %.
    assert table.general_directive.illness_multiplier["ill"] == pytest.approx(38.2 / 36.7, abs=1e-3)
    assert table.general_directive.illness_multiplier["healthy"] == pytest.approx(32.7 / 36.7, abs=1e-3)
    assert table.portable_order.attempt_cpr_share_of_polst == pytest.approx(0.128)


def test_code_status_classes_follow_the_tier_table():
    assert record_stance_class(_FULL) == "full_code"
    assert record_stance_class(_NOT_FULL) == "not_full"
    assert record_stance_class("") == ""


@pytest.mark.parametrize("declined, stance", [(False, "dnr"), (True, "dnr_dni")])
def test_not_for_resuscitation_always_has_a_matching_order(declined, stance):
    for i in range(60):
        plan = _plan(_stay_of(f"POP-{i:06d}", code_status=_NOT_FULL, airway_declined=declined))
        assert plan.order is not None
        assert plan.order.stance == stance
        assert plan.order.kind in ("polst", "dnr_order")
        assert plan.order.date == "2026-03-10T08:00:00"
        assert plan.preference_key == stance
        assert plan.adi_answer == "yes"


def test_full_code_patient_never_gets_a_no_cpr_document():
    kinds = set()
    for i in range(400):
        plan = _plan(_stay_of(f"POP-{i:06d}", code_status=_FULL, deceased=(i % 2 == 0)))
        if plan.order is not None:
            kinds.add((plan.order.kind, plan.order.stance))
            assert plan.order.loinc == "93037-0"
        assert plan.preference_key in (None, "full_code", "living_will")
    assert kinds <= {("polst", "full_code")}


def test_a_full_code_patient_who_lived_has_no_order():
    for i in range(200):
        assert _plan(_stay_of(f"POP-{i:06d}", code_status=_FULL)).order is None


def test_the_order_agrees_with_the_earliest_not_for_resuscitation_stay_over_all_records():
    first = _stay_of("POP-000009", start="2026-02-01T09:00:00", code_status=_FULL)
    second = _stay_of("POP-000009", start="2026-04-01T09:00:00", code_status=_NOT_FULL)
    third = _stay_of("POP-000009", start="2026-05-01T09:00:00", code_status=_NOT_FULL, airway_declined=True)
    facts = directive_facts_by_patient([third, first, second])["POP-000009"]
    plan = plan_for_patient(facts)
    assert plan.order.stance == "dnr"
    assert plan.order.date == "2026-04-01T09:00:00"
    assert plan.first_contact == "2026-02-01T09:00:00"
    # Same facts in another record order: the same plan.
    assert plan_for_patient(directive_facts_by_patient([first, second, third])["POP-000009"]) == plan


def test_general_directive_is_dated_before_first_contact_and_after_adulthood():
    found = 0
    for i in range(600):
        record = _stay_of(f"POP-{i:06d}", age=19, start="2026-03-10T08:00:00")
        plan = _plan(record)
        if plan.general is None:
            continue
        found += 1
        written = datetime.fromisoformat(plan.general.date)
        assert written < datetime.fromisoformat("2026-03-10T08:00:00")
        # Born 2007-01-15: the 18th birthday is 2025-01-15.
        assert written.date() >= date(2025, 1, 15)
    assert found > 0


def test_a_child_has_no_general_directive_and_no_no_answer():
    for i in range(300):
        plan = _plan(_stay_of(f"POP-{i:06d}", age=9, code_status=""))
        assert plan.general is None
        assert plan.adi_answer is None


def test_adults_in_hospital_without_a_document_answer_no():
    answers = {_plan(_stay_of(f"POP-{i:06d}", age=30, chronic=False)).adi_answer for i in range(100)}
    assert answers == {"yes", "no"}
    outpatient = {_plan(_stay_of(f"POP-{i:06d}", age=30, enc_type="outpatient")).adi_answer for i in range(100)}
    assert outpatient == {"yes", None}


def test_completion_rates_follow_the_sourced_age_gradient():
    """Shares of adults with a general directive, against Yadav 2017 (under 65: 31.6 %, 65 and older: 45.6 %)."""

    def share(ages, n):
        hits = 0
        total = 0
        for age in ages:
            for i in range(n):
                total += 1
                hits += _plan(_stay_of(f"POP-{age}-{i}", age=age, chronic=(i % 4 != 0))).general is not None
        return hits / total

    young = share([25, 30, 35, 40, 50, 55, 60], 700)
    old = share([66, 70, 75, 85, 90], 700)
    assert 0.27 < young < 0.37
    assert 0.40 < old < 0.51
    assert old > young


def test_agreement_between_every_document_and_the_stay():
    """No order document contradicts the stay's code status, over a mixed cohort."""
    contradictions = 0
    for i in range(500):
        status = [_FULL, _NOT_FULL, ""][i % 3]
        record = _stay_of(f"POP-{i:06d}", code_status=status, deceased=(i % 5 == 0), airway_declined=(i % 7 == 0))
        plan = _plan(record)
        if plan.order is None:
            assert status != _NOT_FULL
            continue
        klass = record_stance_class(status)
        if (plan.order.stance == "full_code") != (klass == "full_code"):
            contradictions += 1
    assert contradictions == 0


def test_builders_emit_nothing_for_japan():
    record = _stay_of(code_status=_NOT_FULL)
    ctx = _ctx(record, country="JP")
    assert _bb_advance_directives(ctx) == []
    assert _bb_portable_medical_orders(ctx) == []


def _us_resources(record: dict) -> list[dict]:
    ctx = _ctx(record)
    return _bb_advance_directives(ctx) + _bb_portable_medical_orders(ctx)


def test_resources_of_a_dnr_patient_are_coherent():
    record = _stay_of("POP-000042", code_status=_NOT_FULL, airway_declined=True)
    out = _us_resources(record)
    by_type: dict[str, list[dict]] = {}
    for r in out:
        by_type.setdefault(r["resourceType"], []).append(r)
    order_doc = next(d for d in by_type["DocumentReference"] if d["id"] == adi_document_id("POP-000042", "order"))
    assert order_doc["type"]["coding"][0]["code"] in ("93037-0", "84095-9")
    assert order_doc["category"][0]["coding"][0]["code"] == "42348-3"
    assert order_doc["meta"]["profile"] == [
        "http://hl7.org/fhir/us/core/StructureDefinition/us-core-adi-documentreference"
    ]
    assert order_doc["author"] == [{"reference": "Practitioner/DR-IM-001"}]
    assert order_doc["context"]["encounter"][0]["reference"].startswith("Encounter/")
    text = base64.b64decode(order_doc["content"][0]["attachment"]["data"]).decode()
    assert "do not intubate" in text.lower() or "no intubation" in text.lower()
    assert order_doc["date"] == "2026-03-10T08:00:00Z"
    sr = by_type["ServiceRequest"][0]
    assert sr["intent"] == "directive"
    assert sr["reasonReference"] == [{"reference": f"DocumentReference/{order_doc['id']}"}]
    assert sr["code"]["coding"][0]["code"] == "LA33471-6"
    assert sr["status"] == "completed"
    assert sr["encounter"]["reference"] == order_doc["context"]["encounter"][0]["reference"]
    pref = next(o for o in by_type["Observation"] if o["code"]["coding"][0]["code"] == "75773-2")
    assert pref["derivedFrom"] == [{"reference": f"DocumentReference/{order_doc['id']}"}]
    assert "resuscitation" in pref["valueString"]
    assert pref["category"][0]["coding"][0] == {
        "system": "http://hl7.org/fhir/us/core/CodeSystem/us-core-category",
        "code": "treatment-intervention-preference",
        "display": "Treatment Intervention Preference",
    }
    adi = next(o for o in by_type["Observation"] if o["code"]["coding"][0]["code"] == "45473-6")
    assert adi["valueCodeableConcept"]["coding"][0]["code"] == "373066001"
    refs = {e["valueReference"]["reference"] for e in adi["extension"]}
    assert f"DocumentReference/{order_doc['id']}" in refs


def test_every_reference_resolves_inside_the_patient_resources():
    for i in range(80):
        record = _stay_of(f"POP-{i:06d}", code_status=[_FULL, _NOT_FULL][i % 2], deceased=(i % 3 == 0))
        out = _us_resources(record)
        ids = {f"{r['resourceType']}/{r['id']}" for r in out}
        for r in out:
            for ref in _references(r):
                if ref.startswith("DocumentReference/"):
                    assert ref in ids


def _references(node):
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "reference" and isinstance(v, str):
                yield v
            else:
                yield from _references(v)
    elif isinstance(node, list):
        for v in node:
            yield from _references(v)


def test_portable_order_only_in_a_stay_that_matches_the_document():
    not_full = _stay_of("POP-000007", start="2026-04-01T09:00:00", code_status=_NOT_FULL)
    earlier_full = _stay_of("POP-000007", start="2026-02-01T09:00:00", code_status=_FULL)
    facts = directive_facts_by_patient([earlier_full, not_full])["POP-000007"]
    assert _bb_portable_medical_orders(_ctx(earlier_full, facts)) == []
    assert len(_bb_portable_medical_orders(_ctx(not_full, facts))) == 1


def test_the_same_resources_whichever_record_builds_them():
    first = _stay_of("POP-000011", start="2026-02-01T09:00:00", code_status="")
    second = _stay_of("POP-000011", start="2026-04-01T09:00:00", code_status=_NOT_FULL)
    facts = directive_facts_by_patient([first, second])["POP-000011"]
    a = [r for r in _bb_advance_directives(_ctx(first, facts))]
    b = [r for r in _bb_advance_directives(_ctx(second, facts))]
    assert a == b
    assert plan_of(_ctx(first, facts)) == plan_of(_ctx(second, facts))


def test_dates_are_never_after_the_snapshot():
    for i in range(100):
        record = _stay_of(f"POP-{i:06d}", start="2026-06-29T08:00:00", code_status=_NOT_FULL)
        for r in _us_resources(record):
            for key in ("date", "effectiveDateTime", "issued", "authoredOn"):
                if key in r:
                    assert r[key][:10] <= "2026-06-30"


def test_profile_urls_and_extension_urls_are_the_ones_of_the_ig():
    """URLs quoted from hl7.fhir.us.core 9.0.0 (StructureDefinition `.url` and the examples)."""
    from clinosim.modules.output.fhir_r4.conditions.advance_directive_resources import (
        ATTESTER_EXTENSION_URL,
        SUPPORTING_INFO_EXTENSION_URL,
    )

    record = _stay_of("POP-000042", code_status=_NOT_FULL)
    out = _us_resources(record)
    profiles = {r["meta"]["profile"][0] for r in out}
    assert profiles == {
        "http://hl7.org/fhir/us/core/StructureDefinition/us-core-adi-documentreference",
        "http://hl7.org/fhir/us/core/StructureDefinition/us-core-observation-adi-documentation",
        "http://hl7.org/fhir/us/core/StructureDefinition/us-core-treatment-intervention-preference",
        "http://hl7.org/fhir/us/core/StructureDefinition/us-core-servicerequest",
    } | {r["meta"]["profile"][0] for r in out if "care-experience" in r["meta"]["profile"][0]}
    assert ATTESTER_EXTENSION_URL == "http://hl7.org/fhir/5.0/StructureDefinition/extension-DocumentReference.attester"
    assert SUPPORTING_INFO_EXTENSION_URL == "http://hl7.org/fhir/StructureDefinition/workflow-supportingInfo"
