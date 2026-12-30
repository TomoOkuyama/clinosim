"""Issue #5292: a resume writes the records whose output can have changed, and the rest of the output stands."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from clinosim.simulator.state.delta import (
    HeldElsewhere,
    RecordInputs,
    gone_records,
    patients_with_a_lost_resource,
    record_inputs,
    records_to_refresh,
    records_to_write,
)
from clinosim.simulator.state.ledger import (
    LEDGER_FILE,
    Ledger,
    create_ledger,
    deleted_resources,
    merge_ledger,
    open_ledger,
)

pytestmark = pytest.mark.unit

DIGEST = b"d" * 32
END = date(2025, 12, 31)


def _inputs(directory: Path, records: dict[str, dict[str, Any]], end: date = END) -> RecordInputs:
    """The inputs of a CIF that holds exactly ``records``."""
    patients = directory / "structural" / "patients"
    patients.mkdir(parents=True)
    for key, record in records.items():
        (patients / f"{key}.json").write_text(json.dumps(record), encoding="utf-8")
    return record_inputs(directory, "US", end)


def _state(directory: Path, inputs: RecordInputs, dates: dict[str, str | None] | None = None) -> Path:
    """The ledger of a run that wrote every record of ``inputs``; ``dates`` are their next-change dates."""
    directory.mkdir()
    with create_ledger(directory) as ledger:
        for key, (patient, digest) in inputs.digests.items():
            ledger.set_record(key, patient, DIGEST, digest)
            ledger.set_record_contribution(key, patient, {"summary": None}, (dates or {}).get(key, ""))
            ledger.set_patient_next_change(patient, "")
    return directory


Factory = Callable[..., dict[str, Any]]


@pytest.fixture
def three(cif_record_dict_factory: Factory) -> dict[str, dict[str, Any]]:
    """Two visits of one patient and one of another."""
    return {
        "r1": cif_record_dict_factory("P1", "r1", "2025-01-10T09:00:00"),
        "r2": cif_record_dict_factory("P1", "r2", "2025-05-10T09:00:00"),
        "r3": cif_record_dict_factory("P2", "r3", "2025-03-10T09:00:00"),
    }


def test_nothing_is_written_again_when_nothing_changed(tmp_path: Path, three: dict[str, dict[str, Any]]) -> None:
    before = _inputs(tmp_path / "a", three)
    assert records_to_write(before, _state(tmp_path / "s", before), END) == set()


def test_a_new_later_visit_leaves_the_earlier_records_alone(
    tmp_path: Path, three: dict[str, dict[str, Any]], cif_record_dict_factory: Factory
) -> None:
    state = _state(tmp_path / "s", _inputs(tmp_path / "a", three))
    now = _inputs(tmp_path / "b", {**three, "r4": cif_record_dict_factory("P1", "r4", "2025-11-10T09:00:00")})
    assert records_to_write(now, state, END) == {"r4"}


@pytest.mark.parametrize(("lab", "cited"), [("HbA1c", True), ("Sodium", False)])
def test_a_changed_record_brings_the_later_ones_whose_notes_read_it(
    tmp_path: Path, three: dict[str, dict[str, Any]], cif_record_dict_factory: Factory, lab: str, cited: bool
) -> None:
    state = _state(tmp_path / "s", _inputs(tmp_path / "a", three))
    labs = [{"lab_name": lab, "value": 7.1}]
    first = _inputs(
        tmp_path / "b", {**three, "r1": cif_record_dict_factory("P1", "r1", "2025-01-10T09:00:00", lab_results=labs)}
    )
    last = _inputs(
        tmp_path / "c", {**three, "r2": cif_record_dict_factory("P1", "r2", "2025-05-10T09:00:00", lab_results=labs)}
    )
    assert records_to_write(first, state, END) == ({"r1", "r2"} if cited else {"r1"})
    assert records_to_write(last, state, END) == {"r2"}


@pytest.mark.parametrize(
    ("later", "brings_back"),
    [
        ("J45.909", False),  # asthma: says nothing about the earlier visits
        ("E11.22", True),  # ends the uncomplicated diabetes of the earlier visits
        ("N18.6", True),  # ends the staged kidney disease
        ("N18.3", True),  # changes the code of hypertension (US)
        ("I50.9", True),
    ],
)
def test_a_new_condition_brings_back_only_what_it_changes(
    tmp_path: Path, three: dict[str, dict[str, Any]], cif_record_dict_factory: Factory, later: str, brings_back: bool
) -> None:
    state = _state(tmp_path / "s", _inputs(tmp_path / "a", three))
    new = cif_record_dict_factory("P1", "r4", "2025-11-10T09:00:00", patient={"chronic_conditions": [{"code": later}]})
    now = _inputs(tmp_path / "b", {**three, "r4": new})
    assert records_to_write(now, state, END) == ({"r1", "r2", "r4"} if brings_back else {"r4"})
    assert (later in now.facts.first_seen_for("r1")) is brings_back


def test_a_renewal_brings_back_the_record_whose_prescription_it_closes(
    tmp_path: Path, three: dict[str, dict[str, Any]], cif_record_dict_factory: Factory
) -> None:
    def rx(day: str) -> dict[str, Any]:
        items = [{"drug_name": "Lisinopril 10mg", "duration_days": 90, "course": "chronic"}]
        return {"discharge_prescription": {"issue_datetime": day, "items": items}}

    old = {**three, "r2": cif_record_dict_factory("P1", "r2", "2025-05-10T09:00:00", **rx("2025-05-10"))}
    state = _state(tmp_path / "s", _inputs(tmp_path / "a", old, date(2025, 6, 30)))
    now = _inputs(
        tmp_path / "b",
        {**old, "r4": cif_record_dict_factory("P1", "r4", "2025-08-01T09:00:00", **rx("2025-08-01"))},
        date(2025, 8, 31),
    )
    assert records_to_write(now, state, date(2025, 8, 31)) == {"r2", "r4"}


def test_a_date_that_has_come_or_was_never_collected_brings_its_record_alone(
    tmp_path: Path, three: dict[str, dict[str, Any]]
) -> None:
    before = _inputs(tmp_path / "a", three)
    state = _state(tmp_path / "s", before, {"r1": "2025-12-31", "r2": "2026-01-01", "r3": None})
    assert records_to_write(before, state, END) == {"r1", "r3"}


def _fhir(directory: Path, resources: list[tuple[str, str, str, str]], records: dict[str, str]) -> Path:
    """The ledger of a run that built ``(type, id, patient, record)``, in that order, for ``records`` of patients."""
    directory.mkdir()
    with create_ledger(directory) as ledger:
        for rtype, rid, patient, record in resources:
            ledger.own_resource(rtype, rid, patient, record)
            ledger.set_resource_digest(rtype, rid, DIGEST)
        for key, patient in records.items():
            ledger.set_record(key, patient, DIGEST, b"i")
            ledger.set_record_contribution(key, patient, {"summary": None}, "")
    return directory


def test_a_resource_stays_with_an_earlier_record_that_is_not_written(
    tmp_path: Path, three: dict[str, dict[str, Any]]
) -> None:
    facts = _inputs(tmp_path / "a", three).facts
    state = _fhir(tmp_path / "s", [("Allergy", "early", "P1", "r1"), ("Allergy", "late", "P1", "r2")], {})
    with open_ledger(state) as before:
        held = HeldElsewhere(before, facts, {"r2"})
        assert held("Allergy", "early", "r2")
        assert not held("Allergy", "late", "r2")  # its own
        assert not held("Allergy", "new", "r2")  # nobody's yet
        assert held.several == {("Allergy", "early")}
        # A later record that is not written gives the resource up to the earlier one that now builds it.
        assert not HeldElsewhere(before, facts, {"r1"})("Allergy", "late", "r1")
        # A holder that is written too decides by the order of the export itself.
        assert not HeldElsewhere(before, facts, {"r1", "r2"})("Allergy", "early", "r2")


def test_a_lost_resource_that_another_record_may_hold_brings_the_whole_patient(
    tmp_path: Path, three: dict[str, dict[str, Any]]
) -> None:
    inputs = _inputs(tmp_path / "a", three)
    state = _fhir(
        tmp_path / "s",
        [("Allergy", "both", "P1", "r1"), ("Allergy", "both", "P1", "r2"), ("Encounter", "one", "P1", "r1")],
        {"r1": "P1", "r2": "P1"},
    )
    run = _fhir(tmp_path / "run", [("Encounter", "one", "P1", "r1")], {"r1": "P1"})
    assert patients_with_a_lost_resource(state, run, inputs, {"r1"}) == {"P1"}
    assert patients_with_a_lost_resource(state, run, inputs, {"r1", "r2"}) == set()  # really gone
    only = _fhir(tmp_path / "only", [("Allergy", "both", "P1", "r1")], {"r1": "P1"})
    assert patients_with_a_lost_resource(state, only, inputs, {"r1"}) == set()  # no other record built "one"


def test_only_the_resources_of_the_written_records_can_be_gone(tmp_path: Path) -> None:
    state = _fhir(tmp_path / "s", [("Encounter", "e1", "P1", "r1"), ("Encounter", "e2", "P1", "r2")], {})
    run = _fhir(tmp_path / "run", [], {})
    assert deleted_resources(state, run, {"P1"}, {"r2"}) == [("Encounter", "e2", "P1")]


def test_the_merge_keeps_the_rows_of_the_records_that_were_not_written(tmp_path: Path) -> None:
    state = _fhir(
        tmp_path / "s",
        [
            ("Encounter", "e1", "P1", "r1"),
            ("Allergy", "a", "P1", "r1"),
            ("Encounter", "e2", "P1", "r2"),
            ("Encounter", "e3", "P1", "r3"),
        ],
        {"r1": "P1", "r2": "P1", "r3": "P1"},
    )
    run = _fhir(tmp_path / "run", [("Encounter", "e2b", "P1", "r2")], {"r2": "P1"})
    (after := tmp_path / "after").mkdir()
    merge_ledger(state, run, after, {"P1"}, {"r2", "r3"}, {("Allergy", "a")})  # r3 is gone
    with open_ledger(after) as ledger:
        assert sorted(ledger.record_digests()) == ["r1", "r2"]
        assert sorted(rid for _t, rid, _p, _h in ledger.fhir_rows()) == ["a", "e1", "e2b"]
        assert dict(ledger.db.execute("SELECT id, several FROM fhir")) == {"a": 1, "e1": 0, "e2b": 0}


@pytest.mark.parametrize(
    ("patient_date", "kept_record_date", "expected"),
    [("", "", ""), ("2026-05-01", "", "2026-05-01"), ("2026-05-01", "2026-02-01", "2026-02-01")]
    + [("", "2026-02-01", "2026-02-01"), ("2026-05-01", None, None)],
)
def test_a_patient_is_looked_at_again_no_later_than_any_record(
    tmp_path: Path,
    three: dict[str, dict[str, Any]],
    patient_date: str,
    kept_record_date: str | None,
    expected: str | None,
) -> None:
    """The date of a record that was not written comes from an earlier run and still counts."""
    state = _state(tmp_path / "s", _inputs(tmp_path / "a", three), {"r1": kept_record_date, "r2": "2025-01-01"})
    run = _fhir(tmp_path / "run", [], {"r2": "P1"})
    with create_ledger(run) as ledger:
        ledger.set_record("r2", "P1", DIGEST, b"i")
        ledger.set_record_contribution("r2", "P1", {"summary": None}, "")
        ledger.set_patient_next_change("P1", patient_date)
    (after := tmp_path / "after").mkdir()
    merge_ledger(state, run, after, {"P1"}, {"r2"})
    with open_ledger(after) as ledger:
        assert dict(ledger.db.execute("SELECT * FROM patients"))["P1"] == expected


def test_a_date_that_changes_the_insurance_alone_does_not_write_the_record(
    tmp_path: Path, three: dict[str, dict[str, Any]]
) -> None:
    """Issue #5273: the plan year of the Coverage written at r1 ends; r1 keeps its rows and gets the next date."""
    inputs = _inputs(tmp_path / "a", three)
    state = _state(tmp_path / "s", inputs)
    with Ledger(state / LEDGER_FILE) as ledger:
        for key, day in (("r1", "2025-12-31"), ("r2", "2026-12-31")):
            ledger.set_record_contribution(key, "P1", {"summary": None}, "", day)
        for rtype, rid, record in (("Coverage", "c", "r1"), ("Coverage", "c", "r2"), ("Encounter", "e", "r1")):
            ledger.own_resource(rtype, rid, "P1", record)
            ledger.set_resource_digest(rtype, rid, DIGEST)
    assert records_to_write(inputs, state, END) == set()
    assert records_to_refresh(inputs, state, END) == {"r1"}

    run = _fhir(tmp_path / "run", [("Coverage", "c", "P1", "r1")], {})
    with Ledger(run / LEDGER_FILE) as ledger:
        ledger.set_resource_digest("Coverage", "c", b"n" * 32)
        ledger.set_patient_next_change("P1", "")
    (after := tmp_path / "after").mkdir()
    merge_ledger(state, run, after, {"P1"}, set(), (), {"r1": "2027-01-01"})
    with open_ledger(after) as ledger:
        assert ledger.record_digests() == {"r1": DIGEST, "r2": DIGEST, "r3": DIGEST}
        assert {rid: h for _t, rid, _p, h in ledger.fhir_rows()} == {"c": b"n" * 32, "e": DIGEST}
        assert dict(ledger.db.execute("SELECT id, several FROM fhir")) == {"c": 1, "e": 0}
        assert dict(ledger.db.execute("SELECT key, refresh FROM records")) == {
            "r1": "2027-01-01",
            "r2": "2026-12-31",
            "r3": "",
        }
        assert dict(ledger.db.execute("SELECT * FROM patients"))["P1"] == "2026-12-31"


def test_a_record_the_cif_no_longer_holds_is_gone(tmp_path: Path, three: dict[str, dict[str, Any]]) -> None:
    state = _state(tmp_path / "s", _inputs(tmp_path / "a", three))
    assert gone_records(state, {"P1"}, {"r1"}) == {"r2"}
    assert gone_records(state, None, {"r1"}) == {"r2", "r3"}
