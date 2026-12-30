"""Generated narrative (Resource.text) for FHIR resources that carry none (Issue #4836)."""

from __future__ import annotations

import re

from clinosim.modules.output.fhir_r4.post_process.narrative import (
    XHTML_NAMESPACE,
    add_generated_narrative,
    load_narrative_countries,
    narrative_summary,
)


def _observation() -> dict:
    return {
        "resourceType": "Observation",
        "id": "o1",
        "status": "final",
        "code": {"coding": [{"system": "http://loinc.org", "code": "8867-4", "display": "Heart rate"}]},
        "subject": {"reference": "Patient/p1"},
        "effectiveDateTime": "2026-03-01T10:00:00Z",
    }


def test_adds_generated_status_and_escaped_xhtml_div():
    r = _observation()
    r["code"]["coding"][0]["display"] = "A <b> & B"
    assert add_generated_narrative(r)
    assert r["text"]["status"] == "generated"
    div = r["text"]["div"]
    assert div.startswith(f'<div xmlns="{XHTML_NAMESPACE}">') and div.endswith("</div>")
    assert "A &lt;b&gt; &amp; B" in div
    assert not re.search(r"<b>", div)


def test_summary_has_type_code_subject_date_status():
    assert narrative_summary(_observation()) == (
        "Observation; Heart rate; subject Patient/p1; 2026-03-01T10:00:00Z; status final"
    )


def test_existing_text_is_never_overwritten():
    r = _observation()
    r["text"] = {"status": "additional", "div": '<div xmlns="http://www.w3.org/1999/xhtml">own</div>'}
    assert not add_generated_narrative(r)
    assert r["text"]["status"] == "additional"


def test_person_and_organization_names_and_periods():
    patient = {"resourceType": "Patient", "name": [{"given": ["Ann"], "family": "Lee"}], "birthDate": "1980-01-02"}
    assert narrative_summary(patient) == "Patient; Ann Lee; 1980-01-02"
    org = {"resourceType": "Organization", "name": "General Hospital"}
    assert narrative_summary(org) == "Organization; General Hospital"
    enc = {"resourceType": "Encounter", "status": "finished", "period": {"start": "2026-01-01T08:00:00Z"}}
    assert narrative_summary(enc) == "Encounter; 2026-01-01T08:00:00Z; status finished"


def test_deterministic():
    a, b = _observation(), _observation()
    add_generated_narrative(a)
    add_generated_narrative(b)
    assert a == b


def test_only_listed_countries_get_it():
    assert "US" in load_narrative_countries()
