"""Optional per-patient log that records why a rule fired or did not fire (rule name, patient,
encounter, day, verdict and reason), for debugging. It is off by default and changes none of the
generated output.

The log was added so that a contributor can find out why a rule did not fire for one patient
without changing any output (Issue #4594).

``clinosim.log`` events are run- and phase-level and ``clinosim.fired_counters``
counters are aggregates over a run; neither carries a patient, an encounter, a
hospital day or a reason. This module is the third instrument: a rule that has
reached its verdict calls :func:`decision` with the verdict it already holds, and
when the log is on one JSON object per decision is appended to a file::

    {"rule": "discharge.criterion.ventilation", "patient_id": "POP-000012", "encounter_id": "ENC-...",
     "day": 4, "fired": true, "reason": "blocks_release"}

A rule is a dotted name in the namespace of the fired counters
(``complication.hold.hold_antithrombotics`` pairs with the counter
``complication.stop_markers.hold_antithrombotics``), so a contributor can set a
counter beside its decisions. ``jq 'select(.rule == "...")' decisions.log``
answers a question about one rule or one patient.

Like the fired counters, the log is observability only:

- it is **off by default**: with no sink configured :func:`decision` returns at
  once, and the call sites pass only values they already hold (no string is
  built, no list walked for the log);
- it draws no random number and reads no generator, so adding or removing a call
  never moves a stream (determinism spec section 4);
- nothing in the simulation reads it, and nothing of it reaches CIF, FHIR or the
  narratives. The file name ends in ``.log`` (``decisions.log``), which both the
  corpus comparison (``tests/refactor_corpus/run_corpus.py``) and the
  reproducibility hash (``scripts/reproduce.sh``, ``*.json`` and ``*.ndjson``
  only) leave out. It is not written next to a hashed file under another name.

The volume is large (on the order of 10^6 lines at 10,000 patients), so the
sink is opt-in (``clinosim simulate --decision-log``) and ``configure`` takes a
set of rule prefixes to keep a targeted run small.

The module imports nothing from clinosim (standard library only), so every layer
may call it.
"""

from __future__ import annotations

import atexit
import json
from collections.abc import Collection
from pathlib import Path
from typing import IO, Any

_sink: IO[str] | None = None
_prefixes: tuple[str, ...] | None = None


def _close() -> None:
    global _sink
    if _sink is not None:
        _sink.close()
        _sink = None


atexit.register(_close)


def configure(path: str | Path | None, *, rules: Collection[str] | None = None) -> None:
    """Send decisions to ``path`` (one JSON object per line, the file is started anew); ``None`` closes the log.

    ``rules`` keeps only the decisions whose rule equals or starts with one of the
    given prefixes (``{"discharge.criterion"}`` keeps ``discharge.criterion.ventilation``);
    ``None`` keeps every rule. Configuring again replaces the sink (the previous file is closed).
    """
    global _sink, _prefixes
    _close()
    _prefixes = tuple(rules) if rules else None
    if path is not None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        _sink = target.open("w", encoding="utf-8")


def is_enabled() -> bool:
    """Whether a sink is configured."""
    return _sink is not None


def decision(
    rule: str,
    *,
    patient_id: str,
    encounter_id: str,
    fired: bool,
    reason: str | None = None,
    day: int | None = None,
    **fields: Any,
) -> None:
    """Record that ``rule`` was evaluated for the patient's encounter: ``fired`` says whether it acted.

    ``reason`` names why (the verdict's rule id, the criterion, the missing condition); ``day`` is the
    hospital day when the rule runs per day; ``fields`` are further values the caller already holds
    (JSON-encoded; a value that is not JSON is written with ``str``). Returns at once when no sink is configured.
    """
    if _sink is None:
        return
    if _prefixes is not None and not rule.startswith(_prefixes):
        return
    line = {
        "rule": rule,
        "patient_id": patient_id,
        "encounter_id": encounter_id,
        "day": day,
        "fired": fired,
        "reason": reason,
        **fields,
    }
    _sink.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")
