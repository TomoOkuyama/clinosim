"""The one place that knows how a medication stop is written: an order whose display name is
"DISCONTINUE: <drug>" with a stop marker in its id (and a second marker when a complication wrote
it). Other files call this module instead of spelling the text. It sets how stopped medications are
marked in the generated data.

The one place that knows how a medication stop is written (Issue #3989).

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

A marker is built only by :func:`stop_marker_order` (Issue #4180), which also
writes the typed stop event: ``Order.stops_order_id`` (the order the marker
stops) and ``Order.stop_reason`` (a key of :data:`STOP_REASONS`). Both are
required keyword arguments and an unknown reason raises, so no marker is written
without them.

Every key of :data:`STOP_REASONS` has a class in ``reference_data/stop_reasons.yaml``
(Issue #4614): ``replaced`` (another order takes the stopped order's place and names it
in ``Order.prior_order_id``) or ``ended``; the module fails at import when a reason has
no class.

The helpers draw nothing and change no order, except :func:`stop_order`, which
stops the order it is given and records why (Issue #4353).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count
from clinosim.modules._shared import COMPLICATION_HOLD_ORDER_ID_MARKER, MED_STOP_ORDER_ID_MARKER, sanitize_id_token
from clinosim.types.encounter import Order, OrderStatus, OrderType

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


# Issue #4180: why a stop marker stops its drug (``Order.stop_reason``), a key, not text.
STOP_REASON_ARCHETYPE_SWITCH = "archetype_switch"  # a disease-course ``stop:`` entry of the archetype
STOP_REASON_ANTITHROMBOTIC_PLAN = "antithrombotic_plan"  # the stroke antithrombotic plan
STOP_REASON_COMPLICATION_HOLD = "complication_hold"  # a complication holds the drug (a bleed)
STOP_REASON_COMPLICATION_STOP = "complication_stop"  # a complication stops the drug (C. difficile, an NSAID)
STOP_REASON_INTERACTION_YIELD = "interaction_yield"  # the drug yields to a started drug a pair rule keeps (Issue #4249)
STOP_REASON_ADMISSION_HOLD = "admission_hold"  # a protocol or renal rule holds the home medication on admission (#4270)
# Issue #4353: why an order a module stops itself, without a marker, was stopped
# (``Order.stop_reason`` of the stopped order, written by :func:`stop_order`).
STOP_REASON_SUPERSEDED = "superseded"  # a later order of the drug, or of a drug that replaces it, took over
# Issue #4614: a later order replaced it together with another order, and names that other order.
STOP_REASON_SUPERSEDED_WITH_ANOTHER = "superseded_with_another"
STOP_REASON_ORAL_INTAKE_RESUMED = "oral_intake_resumed"  # maintenance IV fluid once the diet is oral
STOP_REASON_MAINTENANCE_FLUID_DAY_LIMIT = "maintenance_fluid_day_limit"  # maintenance IV fluid at its last day
STOP_REASON_SUBCUTANEOUS_INSULIN_TRANSITION = "subcutaneous_insulin_transition"  # ketoacidosis infusions end
STOP_REASON_HEMODYNAMICS_STABLE = "hemodynamics_stable"  # a vasopressor weaned off: out of shock at the MAP target
STOP_REASON_DE_ESCALATION = "de_escalation"  # an empirical antibiotic narrowed by the culture's susceptibilities
# A dose changed for the creatinine clearance: the prophylaxis dose reduced, and (Issue #4316) the marker of a
# running drug whose renal dose band a creatinine result changed, with the order that replaces it.
STOP_REASON_RENAL_DOSE_CHANGE = "renal_dose_change"
STOP_REASON_THERAPEUTIC_ANTICOAGULATION = "therapeutic_anticoagulation"  # prophylaxis ends at the therapeutic start
# Issue #4422: a creatinine result puts the clearance where the label of a running oral drug rules it out.
STOP_REASON_RENAL_WITHHOLD = "renal_withhold"
# Issue #4614: ketoacidosis infusions that end because the ketoacidosis resolved, with no subcutaneous
# insulin order following (the saline and potassium orders, or the insulin infusion when no basal order was placed).
STOP_REASON_KETOACIDOSIS_RESOLVED = "ketoacidosis_resolved"

# Issue #4614: every key has a class in ``reference_data/stop_reasons.yaml``: ``replaced`` (another order takes the
# stopped order's place and names it in ``prior_order_id``) or ``ended`` (nothing takes its place).
STOP_REASON_CLASS_REPLACED = "replaced"


class StopReasonClasses(BaseModel):
    """Schema of ``reference_data/stop_reasons.yaml``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    classes: dict[str, Literal["replaced", "ended"]]


def _load_stop_reason_classes() -> dict[str, str]:
    """The class of every stop reason, validated against the ``STOP_REASON_*`` constants of this module.

    Raises:
        ValueError: a ``STOP_REASON_*`` constant has no class in the data file, or the file
            classifies a key the module does not define.
    """
    rules = StopReasonClasses.model_validate(
        load_data_yaml(Path(__file__).resolve().parent / "reference_data" / "stop_reasons.yaml")
    )
    defined = {
        value
        for name, value in globals().items()
        if name.startswith("STOP_REASON_") and not name.startswith("STOP_REASON_CLASS_") and isinstance(value, str)
    }
    unclassified = sorted(defined - set(rules.classes))
    unknown = sorted(set(rules.classes) - defined)
    if unclassified or unknown:
        raise ValueError(
            f"stop_reasons.yaml does not match the stop reasons of stop_marker.py: unclassified {unclassified}, "
            f"classified but not defined {unknown}"
        )
    return dict(rules.classes)


_STOP_REASON_CLASSES: dict[str, str] = _load_stop_reason_classes()
STOP_REASONS: frozenset[str] = frozenset(_STOP_REASON_CLASSES)
# The reasons whose stopped order a successor order replaces (``Order.prior_order_id``).
REPLACED_STOP_REASONS: frozenset[str] = frozenset(
    key for key, cls in _STOP_REASON_CLASSES.items() if cls == STOP_REASON_CLASS_REPLACED
)


def stop_reason_class(stop_reason: str) -> str:
    """``replaced`` or ``ended``: the class of a key of :data:`STOP_REASONS`.

    Raises:
        ValueError: ``stop_reason`` is not a key of :data:`STOP_REASONS`.
    """
    try:
        return _STOP_REASON_CLASSES[stop_reason]
    except KeyError:
        raise ValueError(f"unknown stop reason {stop_reason!r}; expected one of {sorted(STOP_REASONS)}") from None


# The reasons whose marker id carries ``COMPLICATION_HOLD_ORDER_ID_MARKER``.
_COMPLICATION_STOP_REASONS = frozenset({STOP_REASON_COMPLICATION_HOLD, STOP_REASON_COMPLICATION_STOP})


def stop_marker_order(
    drug_name: str,
    *,
    stops_order_id: str,
    stop_reason: str,
    encounter_id: str,
    day: int,
    label: str,
    patient_id: str,
    ordered_datetime: datetime,
    urgency: str,
    clinical_intent: str,
    clinical_intent_ja: str,
    id_drug: str = "",
    stop_action: str = "",
) -> Order:
    """The stop marker of ``drug_name``: a placed medication ``Order`` named
    ``DISCONTINUE: <drug_name>`` (:func:`make_stop_marker`) with the id
    :func:`make_stop_order_id` of ``encounter_id``, ``day``, ``label`` and
    ``id_drug`` (default ``drug_name``), a complication-hold id for a
    complication reason, and the typed stop event (Issue #4180).

    Args:
        stops_order_id: the id of the order the marker stops, the running order
            of the drug when the marker is written. ``""`` only when no order of
            the drug runs then, in two cases: a home medication held on
            admission by a disease protocol or for the kidneys
            (``admission_hold``, Issue #4270), which
            no order of the stay gives, so the field stays empty; and the
            planned VTE prophylaxis a bleed holds during the stay's loop, whose
            order the prophylaxis enricher places after the loop and names on
            the marker when it places one (Issue #4299).
        stop_reason: a key of :data:`STOP_REASONS`.
        stop_action: the complication stop action that writes the marker
            (Issue #4337, ``Order.stop_action``; not written to CIF), or that an
            archetype's stop names (Issue #4429, ``stop_action`` beside the
            ``stop`` list), ``""`` for every other writer.

    Raises:
        TypeError: ``stops_order_id`` is not a string.
        ValueError: ``stop_reason`` is not a key of :data:`STOP_REASONS`.
    """
    if not isinstance(stops_order_id, str):
        raise TypeError(f"stops_order_id must be a string, not {type(stops_order_id).__name__}")
    if stop_reason not in STOP_REASONS:
        raise ValueError(f"unknown stop reason {stop_reason!r}; expected one of {sorted(STOP_REASONS)}")
    return Order(
        order_id=make_stop_order_id(
            encounter_id,
            day,
            label,
            id_drug or drug_name,
            complication_hold=stop_reason in _COMPLICATION_STOP_REASONS,
        ),
        patient_id=patient_id,
        order_type=OrderType.MEDICATION,
        display_name=make_stop_marker(drug_name),
        urgency=urgency,
        clinical_intent=clinical_intent,
        clinical_intent_ja=clinical_intent_ja,
        ordered_datetime=ordered_datetime,
        status=OrderStatus.PLACED,
        stops_order_id=stops_order_id,
        stop_reason=stop_reason,
        stop_action=stop_action,
    )


def stop_order(order: Any, *, stop_reason: str) -> None:
    """Stop ``order`` and record why (Issue #4353): ``status`` stopped and
    ``Order.stop_reason`` ``stop_reason``, a key of :data:`STOP_REASONS`.

    Every site that stops an order without a stop marker calls it, and the
    post-stay stop flip calls it with the reason of the marker that ends the
    order, so a stopped order carries the reason of the decision that ended it.
    The order's end time is the caller's. Draws nothing.

    Raises:
        ValueError: ``stop_reason`` is not a key of :data:`STOP_REASONS`.
    """
    if stop_reason not in STOP_REASONS:
        raise ValueError(f"unknown stop reason {stop_reason!r}; expected one of {sorted(STOP_REASONS)}")
    order.status = OrderStatus.STOPPED
    order.stop_reason = stop_reason
    count(f"order.stop_reason.recorded.{stop_reason}")
