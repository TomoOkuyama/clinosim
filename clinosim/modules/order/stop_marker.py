"""The one place that knows how a medication stop is written (Issue #3989).

A medication stop is an ``Order`` whose ``display_name`` is ``DISCONTINUE: <drug>``
and whose id carries ``MED_STOP_ORDER_ID_MARKER`` (``-STOP-``); a stop a
complication wrote also carries ``COMPLICATION_HOLD_ORDER_ID_MARKER``
(``-COMPHOLD-``). No other file spells the text or the id markers: it calls
this module (medication-lifecycle spec section 5).

Reads come in two named forms because the call sites differ in what they accept
today, and the helper keeps both rather than merging them:

* *strict* (``is_stop_marker``, ``is_stop_order_id``): a typed ``Order`` (or a
  bare name or id string, or a dict); the field is read directly, so an object
  without it raises ``AttributeError`` and a non-string value raises, as the
  inline ``(o.display_name or "").startswith(...)`` did;
* *lenient* (``is_stop_marker_lenient``, ``is_stop_order_id_lenient``): a
  duck-typed record order; a missing field reads as empty and the value goes
  through ``str(... or "")``, as ``str(getattr(o, "display_name", "") or "")``
  did.

The helpers draw nothing and change no order.
"""

from __future__ import annotations

from typing import Any

from clinosim.modules._shared import COMPLICATION_HOLD_ORDER_ID_MARKER, MED_STOP_ORDER_ID_MARKER, sanitize_id_token

_STOP_MARKER_PREFIX = "DISCONTINUE:"


def _field(obj: Any, key: str, *, lenient: bool) -> Any:
    """``obj`` itself when it is a string, ``obj[key]`` of a dict, else the attribute."""
    if obj is None or isinstance(obj, str):
        return obj
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None) if lenient else getattr(obj, key)


def _text(obj: Any, key: str, *, lenient: bool) -> str:
    value = _field(obj, key, lenient=lenient) or ""
    return str(value) if lenient else value


def is_stop_marker(order_or_name: Any) -> bool:
    """Whether the order (or its display name) is a ``DISCONTINUE: <drug>`` stop, strict form."""
    return _text(order_or_name, "display_name", lenient=False).startswith(_STOP_MARKER_PREFIX)


def is_stop_marker_lenient(order_or_name: Any) -> bool:
    """:func:`is_stop_marker` for a duck-typed record order (missing field and non-string tolerated)."""
    return _text(order_or_name, "display_name", lenient=True).startswith(_STOP_MARKER_PREFIX)


def stopped_drug(order_or_name: Any) -> str:
    """The drug a stop marker names: the text after ``DISCONTINUE:``, stripped.

    A name that is not a marker is returned stripped, as ``removeprefix`` does.
    """
    return _text(order_or_name, "display_name", lenient=False).removeprefix(_STOP_MARKER_PREFIX).strip()


def make_stop_marker(drug_name: str) -> str:
    """The ``display_name`` of the stop of ``drug_name``."""
    return f"{_STOP_MARKER_PREFIX} {drug_name}"


def is_stop_order_id(order_or_id: Any) -> bool:
    """Whether the order id (an order or the id string) carries the stop marker, strict form."""
    return MED_STOP_ORDER_ID_MARKER in _text(order_or_id, "order_id", lenient=False)


def is_stop_order_id_lenient(order_or_id: Any) -> bool:
    """:func:`is_stop_order_id` for a duck-typed record order."""
    return MED_STOP_ORDER_ID_MARKER in _text(order_or_id, "order_id", lenient=True)


def is_complication_hold(order: Any) -> bool:
    """Whether the order id carries both the stop and the complication-hold marker."""
    order_id = _text(order, "order_id", lenient=False)
    return MED_STOP_ORDER_ID_MARKER in order_id and COMPLICATION_HOLD_ORDER_ID_MARKER in order_id


def make_stop_order_id(encounter_id: str, day: int, label: str, drug: str, *, complication_hold: bool = False) -> str:
    """The id of a stop marker: ``ORD-<enc>-STOP-D<day>-<label>-<drug8>``, or, for a
    complication's hold, ``ORD-<enc>-STOP-D<day>-COMPHOLD-<label>-<drug8>``.

    ``label`` is the marker's index within its writer (``"0"``, ``"AT1"``); ``drug8``
    is the drug sanitized and cut to 8 characters (``sanitize_id_token``).
    """
    token = sanitize_id_token(drug, 8)
    if complication_hold:
        return f"ORD-{encounter_id}{MED_STOP_ORDER_ID_MARKER}D{day}{COMPLICATION_HOLD_ORDER_ID_MARKER}{label}-{token}"
    return f"ORD-{encounter_id}{MED_STOP_ORDER_ID_MARKER}D{day}-{label}-{token}"
