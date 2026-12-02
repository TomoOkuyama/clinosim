"""Frequency labels of an order: the cadence and as-needed (PRN) facts.

A frequency label ("bid", "q4-6h PRN", "PRN up to 3x/day", "weekly") is a
clinical fact of the order. The label vocabulary is the token table
``codes/data/frequency-tokens.yaml`` (the one ``engine._freq_per_day`` reads).
The simulator, the narrative and the FHIR adapter decide "is this as-needed"
and "what frequency does this text state" here, not in the output layer
(Issue #4508). ``resolve_timing_repeat`` returns the cadence in the shape of a
FHIR ``Timing.repeat`` sub-dict; building the ``Timing`` resource stays in the
FHIR adapter (``fhir_r4/lib/dosage.py``).
"""

from __future__ import annotations

import re
from typing import Any

# Issue #1348: frequency-label → cadence in the shape of FHIR Dosage.timing.repeat
# (frequency, period, periodUnit). Case-insensitive lookup. UCUM units: "h" hour, "d" day, "wk" week, "mo" month.
# `nightly` is once-daily at hs; not a distinct cadence from `qhs` but the label
# is common in disease-YAML mental-health / chronic-med lists so it gets an
# explicit entry.
# Frequency label → FHIR Timing.repeat (frequency, period, periodUnit).
# Backed by `clinosim/codes/data/frequency-tokens.yaml` (post-#1880
# review, hardcoded-audit Finding 20) — the same yaml the order
# engine's `_freq_per_day()` reads, so cadence vocabulary stays
# consistent across the two paths.


def _freq_label_timing() -> dict[str, tuple[int, int, str]]:
    from clinosim.locale.loader import load_frequency_tokens

    return dict(load_frequency_tokens())


# Issue #2613: interval ranges ("q4-6h") and PRN caps ("(max 2/day)",
# "up to 3x/day") in a frequency label.
_INTERVAL_RANGE = re.compile(r"q(\d+)\s*-\s*(\d+)\s*h")
_MAX_PER_DAY = re.compile(r"\(\s*max\s+(\d+)\s*(?:x\s*)?/\s*day\s*\)")
_UP_TO_PER_DAY = re.compile(r"up\s+to\s+(\d+)\s*(?:x\s*)?/\s*day")


def frequency_in_text(text: str) -> str:
    """The frequency label written inside a dose text ("70mg PO weekly" →
    "weekly"), or "" (Issue #2613). Interval ranges first, then the
    frequency-token table, longest token first; a trailing PRN is kept."""
    if not text:
        return ""
    m = re.search(r"q\d+\s*-\s*\d+\s*h(?:\s+prn)?", text, re.IGNORECASE)
    if m:
        return m.group(0)
    for token in sorted(_freq_label_timing(), key=len, reverse=True):
        m = re.search(rf"(?<![\w-]){re.escape(token)}(?![\w-])(?:\s+prn)?", text, re.IGNORECASE)
        if m:
            return m.group(0)
    return ""


def _split_prn_suffix(flow: str) -> tuple[str, bool]:
    """Strip a trailing ` prn` / ` as needed` suffix so `q6h PRN` splits into
    (`q6h`, True). The cadence still emits a `timing.repeat`, and PRN sets
    `asNeededBoolean=true` in parallel (FHIR-valid: "up to every 6 hours as
    needed").
    """
    for suffix in (" prn", " as needed", " when required"):
        if flow.endswith(suffix):
            return flow[: -len(suffix)].strip(), True
    return flow, False


def is_as_needed_frequency(freq_raw: str | None) -> bool:
    """Whether a frequency label is an as-needed one ("prn", "q4-6h PRN",
    "PRN up to 3x/day"), exactly as the prescription timing reads it.

    The one PRN predicate of the outpatient prescription (a rescue inhaler is
    not renewed at every visit, Issue #1318) and of the note that compares the
    prescription with the home medications (Issue #3878)."""
    return resolve_timing_repeat(str(freq_raw or ""))[1]


def resolve_timing_repeat(
    freq_raw: str | None,
    freq_per_day: int | None = None,
) -> tuple[dict[str, Any] | None, bool]:
    """Resolve a raw frequency label (or explicit ``freq_per_day``) to a FHIR
    ``timing.repeat`` sub-dict + a PRN flag.

    Returns ``(repeat_dict, is_prn)``:

      * ``repeat_dict`` — ``{"frequency": N, "period": P, "periodUnit":
        "d"|"wk"|"mo"|"h"}`` or ``None`` when the label is unknown and no
        ``freq_per_day`` is supplied.
      * ``is_prn`` — ``True`` when the label is bare PRN or a PRN-suffixed
        cadence (``q6h PRN`` etc.). Callers should also set
        ``asNeededBoolean=true`` on the parent ``dosageInstruction``.

    Shared by ``build_dosage_instruction`` (inpatient / order-driven path)
    and ``_build_discharge_medication_request`` (discharge / outpatient
    renewal path) so both emit sites use one lookup table and stay in sync
    with new labels declared in disease / chronic YAML. Issue #1348.
    """
    if freq_per_day and (not freq_raw or not freq_raw.strip()):
        return {"frequency": int(freq_per_day), "period": 1, "periodUnit": "d"}, False
    if not freq_raw:
        return None, False
    # Issue #2613: "(max N/day)" / "up to Nx/day" cap a PRN regimen.
    _flow = freq_raw.lower().strip()
    _max_per_day: int | None = None
    for _cap in (_MAX_PER_DAY, _UP_TO_PER_DAY):
        _m = _cap.search(_flow)
        if _m:
            _max_per_day = int(_m.group(1))
            _flow = (_flow[: _m.start()] + _flow[_m.end() :]).strip()
    _flow = " ".join(_flow.split())
    _flow, _prn = _split_prn_suffix(_flow)
    if _flow == "prn" or _flow.startswith("prn "):
        # "PRN" / "PRN after each loose stool": as needed, no fixed cadence.
        _flow, _prn = "", True
    _range = _INTERVAL_RANGE.fullmatch(_flow)
    if _range:
        return {
            "frequency": 1,
            "period": int(_range.group(1)),
            "periodMax": int(_range.group(2)),
            "periodUnit": "h",
        }, _prn
    if _flow in ("once", "stat"):
        # Issue #2866: a one-time dose is one occurrence, not a daily cadence.
        return {"count": 1}, _prn
    if _flow in ("prn", "as needed", "when required", ""):
        if _max_per_day:
            return {"frequency": 1, "frequencyMax": _max_per_day, "period": 1, "periodUnit": "d"}, True
        return None, True
    _timing = _freq_label_timing().get(_flow)
    if _timing is None:
        # Unknown label — fall back to caller-supplied freq_per_day if any.
        if freq_per_day:
            return {"frequency": int(freq_per_day), "period": 1, "periodUnit": "d"}, _prn
        return None, _prn
    _f, _p, _u = _timing
    return {"frequency": _f, "period": _p, "periodUnit": _u}, _prn
