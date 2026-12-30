"""Evaluates the record rules that contradict a review-of-systems (ROS) pertinent negative, so that a negative such as
"no head strike" is left out of the note when the encounter's record shows otherwise (for example a head CT with a
contusion).

``hpi_pertinent_negatives.yaml`` lists, per negative, the rules it is
``contradicted_by``; a negative one of whose rules holds for the encounter is
left out of the ROS ("no head strike" next to a head CT that shows a
contusion). The rules are evaluated here; which negative uses which rule is
data. The rule names are the ROS-contradiction entries of the condition-name
registry (``clinical_course/predicates.py::NAMED_CONDITIONS``, Issue #4490),
which the YAML loader checks. History is a fact of the encounter, so every imaging study of the
encounter counts, not only the reads signed before the note.

Background: see Issue #3391 for the discussion behind this module.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from clinosim.fired_counters import count
from clinosim.modules._shared import get_attr_or_key as _o

__all__ = ["RULES", "is_contradicted"]

#: Modalities of a head study that reads brain injury (DICOM codes).
#: A GCS total below this is impaired consciousness (a fully alert patient scores the scale's maximum).
_GCS_ALERT = 15

_HEAD_MODALITIES = ("CT", "MR")


def _disease_id(ctx: Any) -> str:
    protocol = getattr(ctx, "disease_protocol", None)
    return str(_o(protocol, "disease_id", "") or "") or str(getattr(ctx, "principal_disease_id", "") or "")


def is_head_imaging_abnormal(ctx: Any) -> bool:
    """A head CT/MRI of the encounter whose impression is an abnormal read
    (a study of an unknown read does not count)."""
    from clinosim.modules.imaging.engine import imaging_report_is_abnormal, load_body_sites

    disease_id = _disease_id(ctx)
    head_snomed = (load_body_sites().get("head") or {}).get("snomed")
    if not disease_id or not head_snomed:
        return False
    for study in getattr(ctx, "imaging_studies", None) or []:
        modality = str(_o(study, "modality_code", "") or "")
        if modality not in _HEAD_MODALITIES or str(_o(study, "body_site_snomed", "") or "") != head_snomed:
            continue
        report = _o(study, "report", None) or {}
        impressions = tuple(str(_o(report, k, "") or "") for k in ("impression_text", "impression_text_ja"))
        if imaging_report_is_abnormal(disease_id, modality, head_snomed, impressions):
            return True
    return False


def is_consciousness_impaired(ctx: Any) -> bool:
    """The arrival reading (``ctx.vitals[0]``) is below Alert on AVPU or has a
    GCS below 15."""
    vitals = getattr(ctx, "vitals", None) or []
    if not vitals:
        return False
    arrival = vitals[0]
    avpu = str(_o(arrival, "consciousness_level", "") or "")
    gcs = _o(arrival, "gcs_score", None)
    return (avpu not in ("", "A")) or (isinstance(gcs, int) and gcs < _GCS_ALERT)


def is_fever_present(ctx: Any) -> bool:
    """The first recorded temperature of the encounter (the arrival or
    admission reading) is not clear of a fever: at or above the ``fever``
    finding's exit threshold of
    ``observation/reference_data/clinical_findings.yaml`` (37.5 °C, the
    temperature below which a progress note counts a fever as gone), so "no
    fever" is not written next to "T 38.5°C" (Issues #3558, #4502, #4559)."""
    from clinosim.modules.observation.findings import exit_threshold

    for vital in getattr(ctx, "vitals", None) or []:
        temp = _o(vital, "temperature_celsius", None)
        if isinstance(temp, (int, float)):
            return float(temp) >= exit_threshold("fever")
    return False


RULES: dict[str, Callable[[Any], bool]] = {
    "head_imaging_abnormal": is_head_imaging_abnormal,
    "consciousness_impaired": is_consciousness_impaired,
    "fever_present": is_fever_present,
}


def is_contradicted(rules: tuple[str, ...], ctx: Any) -> bool:
    """Whether any of ``rules`` holds for the encounter of ``ctx`` (in order, stopping at the
    first that holds). Fired counters ``ros.contradicted_by.<rule>`` (evaluated) and
    ``.<rule>.holds`` (True)."""
    for rule in rules:
        holds = RULES[rule](ctx)
        count(f"ros.contradicted_by.{rule}")
        count(f"ros.contradicted_by.{rule}.holds", when=holds)
        if holds:
            return True
    return False
