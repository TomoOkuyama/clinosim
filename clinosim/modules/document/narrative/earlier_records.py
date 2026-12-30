"""What the notes of a visit read of the patient's other records, as one small part of a record.

A note cites earlier results (``prior_lab_results``), names an earlier operation (``prior_procedures``) and tells what
happened since the last visit (``interval_encounters``). :func:`cited_part` keeps those values and leaves out the rest,
in the shape of a record, so the readers of the patient's records read it as well. A run that goes on keeps this part
of a finished visit instead of the record (``simulator/state/record_extract.py``, Issue #5273).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from functools import lru_cache
from typing import Any

from clinosim.modules.document.narrative._interval_events import PROCEDURE_KEYS
from clinosim.modules.document.narrative._narrative_interpretation_thresholds import load_notable_lab_rules
from clinosim.modules.document.narrative._outpatient_results import load_outpatient_results
from clinosim.modules.observation.engine import canonical_lab_name

_EVENT_VALUES = ("visit_type", "visit_condition_id")
_DIAGNOSIS_VALUES = ("discharge_diagnosis_code", "admission_diagnosis_code")
# Besides the keys of an interval event, what the operative note names an earlier operation by.
_PROCEDURE_VALUES = (*PROCEDURE_KEYS, "procedure_id", "implants_used")
_LAB_VALUES = ("lab_name", "value", "unit", "result_datetime")


def stated(source: Mapping[str, Any] | None, names: Iterable[str]) -> dict[str, Any]:
    """The ``names`` of ``source`` that say something; a number 0 does."""
    found = {n: (source or {}).get(n) for n in names}
    return {n: v for n, v in found.items() if v is not None and v is not False and v != "" and v != []}


@lru_cache(maxsize=1)
def _cited_labs() -> frozenset[str]:
    """The canonical names, in lower case, of the results a later note may cite."""
    return frozenset(
        {a.lower() for a in load_outpatient_results().prior_lab_analytes}
        | {load_notable_lab_rules().aki.analyte.lower()}
    )


def cited_part(record: Mapping[str, Any]) -> dict[str, Any]:
    """The part of ``record``, a CIF record as its file holds it, that later notes read, besides its encounters."""
    own = {str(e.get("encounter_id") or "") for e in record.get("encounters") or []}
    given_at = {str(i.get("encounter_id") or "") for i in record.get("immunizations") or []}
    return {
        "condition_event": stated(record.get("condition_event"), _EVENT_VALUES),
        "clinical_diagnosis": stated(record.get("clinical_diagnosis"), _DIAGNOSIS_VALUES),
        "procedures": [stated(p, _PROCEDURE_VALUES) for p in record.get("procedures") or []],
        "lab_results": [
            stated(lab, _LAB_VALUES)
            for lab in record.get("lab_results") or []
            if canonical_lab_name(str(lab.get("lab_name") or "")).lower() in _cited_labs()
        ],
        "immunizations": [{"encounter_id": e} for e in sorted(own & given_at) if e],
    }
