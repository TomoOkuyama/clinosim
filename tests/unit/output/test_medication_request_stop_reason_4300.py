"""A stopped MedicationRequest states why it was stopped (Issue #4300).

A stop marker (``DISCONTINUE: <drug>``) carries a typed ``stop_reason`` and the
id of the order it stops (``stops_order_id``). The MedicationRequest of that
order gives the reason in the output language: ``statusReason.text`` for US
(``status`` is ``stopped``); for JP, where the eCS profile pins ``status`` to
``completed``, a note beside the existing actual-state note and no
``statusReason`` (a reason for a ``completed`` status would contradict it).
No code is emitted: no concept of the HL7 ``medicationrequest-status-reason``
code system says why these markers stop a drug.
"""

from __future__ import annotations

from typing import Any

import pytest

from clinosim.locale.i18n import t
from clinosim.modules.order.stop_marker import STOP_REASONS
from clinosim.modules.output.fhir_r4.medications.medications import (
    _build_medication_request,
    stop_reasons_by_stopped_order,
)

pytestmark = pytest.mark.unit

_RUNNING = "ORD-ENC-1-7"
_ENC = "ENC-1"


def _order(order_id: str = _RUNNING, status: str = "stopped") -> dict[str, Any]:
    return {
        "order_id": order_id,
        "display_name": "Heparin 5000 units SC q8h",
        "order_type": "medication",
        "ordered_datetime": "2026-06-17T10:00:00",
        "encounter_id": _ENC,
        "status": status,
        "clinical_intent": "dvt_prophylaxis",
    }


def _marker(reason: str, stops: str = _RUNNING) -> dict[str, Any]:
    return {
        "order_id": f"ORD-{_ENC}-STOP-D2-0-Heparin",
        "display_name": "DISCONTINUE: Heparin",
        "order_type": "medication",
        "status": "placed",
        "stops_order_id": stops,
        "stop_reason": reason,
    }


def _mr(country: str, reason: str, status: str = "stopped") -> dict[str, Any]:
    order = _order(status=status)
    index = stop_reasons_by_stopped_order([order, _marker(reason)])
    return _build_medication_request(
        order,
        "P1",
        country,
        _ENC,
        encounter_type="inpatient",
        stop_reason=index.get(order["order_id"], ""),
    )


@pytest.mark.parametrize("reason", sorted(STOP_REASONS))
def test_us_stopped_order_carries_the_reason_in_english(reason: str) -> None:
    mr = _mr("US", reason)
    expected = t(f"fhir_emit_text.medication_stop_reason_{reason}", "en")
    assert expected and expected != f"fhir_emit_text.medication_stop_reason_{reason}"
    assert mr["status"] == "stopped"
    assert mr["statusReason"] == {"text": expected}


@pytest.mark.parametrize("reason", sorted(STOP_REASONS))
def test_jp_status_stays_completed_and_the_reason_is_in_japanese_note(reason: str) -> None:
    mr = _mr("JP", reason)
    ja = t(f"fhir_emit_text.medication_stop_reason_{reason}", "ja")
    assert mr["status"] == "stopped"  # pinned to completed later, by the JP post-process
    assert "statusReason" not in mr
    assert {"text": t("fhir_emit_text.medication_stop_reason_note", "ja", reason=ja)} in mr["note"]


@pytest.mark.parametrize("reason", sorted(STOP_REASONS))
def test_every_reason_has_english_and_japanese_text(reason: str) -> None:
    key = f"fhir_emit_text.medication_stop_reason_{reason}"
    en, ja = t(key, "en"), t(key, "ja")
    assert en and ja and en != ja
    assert not any("぀" <= ch <= "鿿" for ch in en)


def test_order_without_a_marker_has_no_reason() -> None:
    mr = _build_medication_request(_order(), "P1", "US", _ENC, encounter_type="inpatient")
    assert "statusReason" not in mr


def test_reason_only_where_the_request_is_stopped() -> None:
    mr = _mr("US", "complication_hold", status="placed")
    assert mr["status"] != "stopped"
    assert "statusReason" not in mr


def test_index_skips_markers_without_an_order_and_non_markers() -> None:
    orders = [_order(), _marker("admission_hold", stops=""), _marker("complication_hold")]
    assert stop_reasons_by_stopped_order(orders) == {_RUNNING: "complication_hold"}
