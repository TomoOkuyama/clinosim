"""A lab Observation id follows the order's own id, not its position (Issue #4301).

Adding or removing another order of the record (a stop marker, a hold, an extra
dose) must not rename the lab Observations after it, nor break the
``DiagnosticReport.result`` and ``ClinicalImpression.finding`` references to them.
"""

from __future__ import annotations

import re
from datetime import datetime

import pytest

from clinosim.modules.order.stop_marker import stop_marker_order
from clinosim.modules.output.fhir_r4.conditions.clinical_impression import _build_clinical_impression
from clinosim.modules.output.fhir_r4.labs.diagnostic_report import build_lab_panel_reports
from clinosim.modules.output.fhir_r4.labs.observations import _bb_labs
from clinosim.modules.output.fhir_r4.lib.context import BundleContext

_ENC = "ENC-STABLE-1"
_FHIR_ID = re.compile(r"^[A-Za-z0-9\-.]{1,64}$")


def _lab(name: str, value: float, n: int, flag: str = "") -> dict:
    return {
        "order_type": "lab",
        "order_id": f"ORD-{_ENC}-L{n:02d}",
        "order_code": name,
        "display_name": name,
        "encounter_id": _ENC,
        "ordered_datetime": "2026-05-12T08:00:00",
        "result": {
            "lab_name": name,
            "value": value,
            "unit": "x",
            "flag": flag,
            "result_datetime": f"2026-05-12T09:{n:02d}:00",
        },
    }


def _labs() -> list[dict]:
    names = [("WBC", 8.2), ("Hb", 13.5), ("Hct", 40.1), ("Plt", 210.0), ("Na", 150.0)]
    return [_lab(name, value, i, "H" if name == "Na" else "") for i, (name, value) in enumerate(names)]


def _marker() -> dict:
    marker = stop_marker_order(
        "Heparin",
        stops_order_id="ORD-HEP-1",
        stop_reason="complication_hold",
        encounter_id=_ENC,
        day=1,
        label="hold",
        patient_id="POP-1",
        ordered_datetime=datetime(2026, 5, 12, 7, 0),
        urgency="routine",
        clinical_intent="hold",
        clinical_intent_ja="中止",
    )
    return {
        "order_type": "medication",
        "order_id": marker.order_id,
        "display_name": marker.display_name,
        "encounter_id": _ENC,
        "stops_order_id": marker.stops_order_id,
        "stop_reason": marker.stop_reason,
    }


def _ctx(orders: list[dict], country: str) -> BundleContext:
    return BundleContext(
        record={"patient": {"patient_id": "POP-1"}, "orders": orders},
        country=country,
        roster_map={},
        hospital_config={},
        patient_data={"patient_id": "POP-1"},
        patient_id="POP-1",
        is_readmission=False,
        prior_encounter_id=None,
        primary_dx_code="",
        admit_dx_code="",
        admit_dx_system="",
        primary_enc_id=_ENC,
        patient_sex="F",
    )


def _id_by_lab(orders: list[dict], country: str) -> dict[str, str]:
    """Observation.id per lab (each fixture lab has its own name)."""
    return {obs["code"]["text"]: obs["id"] for obs in _bb_labs(_ctx(orders, country))}


@pytest.mark.parametrize("country", ["US", "JP"])
@pytest.mark.parametrize("position", [0, 2, 5])
def test_inserting_a_stop_marker_keeps_every_lab_observation_id(country: str, position: int) -> None:
    labs = _labs()
    before = _id_by_lab(labs, country)
    assert len(before) == len(labs)
    with_marker = list(labs)
    with_marker.insert(position, _marker())
    after = _id_by_lab(with_marker, country)
    assert after == before
    assert len(set(before.values())) == len(before)
    assert all(_FHIR_ID.match(i) for i in before.values())


@pytest.mark.parametrize("country", ["US", "JP"])
def test_diagnostic_report_results_follow_the_observation_ids(country: str) -> None:
    labs = _labs()
    with_marker = [_marker(), *labs]
    obs_ids = {o["id"] for o in _bb_labs(_ctx(with_marker, country))}
    refs_without = sorted(
        r["reference"] for dr in build_lab_panel_reports(_ctx(labs, country)) for r in dr.get("result", [])
    )
    refs_with = sorted(
        r["reference"] for dr in build_lab_panel_reports(_ctx(with_marker, country)) for r in dr.get("result", [])
    )
    assert refs_with and refs_with == refs_without
    assert {r.removeprefix("Observation/") for r in refs_with} <= obs_ids


def test_clinical_impression_findings_follow_the_observation_ids() -> None:
    labs = _labs()

    def findings(orders: list[dict]) -> list[str]:
        record = {"patient": {"patient_id": "POP-1"}, "orders": orders}
        imp = {"impression_id": f"ci-{_ENC}-1", "encounter_id": _ENC, "date": datetime(2026, 5, 12, 12, 0)}
        res = _build_clinical_impression(imp, "POP-1", "US", record=record)
        return [f["itemReference"]["reference"] for f in res["finding"]]

    base = findings(labs)
    assert base
    assert findings([_marker(), *labs]) == base
    obs_ids = {o["id"] for o in _bb_labs(_ctx(labs, "US"))}
    assert {r.removeprefix("Observation/") for r in base} <= obs_ids
