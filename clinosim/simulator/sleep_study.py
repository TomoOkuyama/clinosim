"""Generates the result of the baseline polysomnography (sleep study) of a patient with obstructive sleep apnea (OSA):
the apnea-hypopnea index (AHI, breathing pauses per hour of sleep) is one draw, and
`reference_data/sleep_study.yaml` gives the severity bands.

``reference_data/sleep_study.yaml`` holds the AHI severity bands and the
procedure the result belongs to. The AHI is one draw from the visit's RNG.

Background: see Issue #3837 for the discussion behind this module.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
from pydantic import BaseModel, ConfigDict, model_validator

from clinosim.datafiles import load_data_yaml
from clinosim.locale.i18n import t
from clinosim.locale.loader import order_test_display
from clinosim.types.encounter import Encounter, Order, OrderResult, OrderStatus, OrderType

__all__ = ["sleep_study_ahi", "sleep_study_result_order", "load_sleep_study_rules"]

_YAML = Path(__file__).resolve().parent / "reference_data" / "sleep_study.yaml"
_UNIT = "{events}/h"


class SleepStudyRules(BaseModel):
    """Schema of ``reference_data/sleep_study.yaml``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    analyte: str
    procedure_snomed: str
    condition_prefix: str
    abnormal_from: float
    severity_bands: dict[str, tuple[float, float]]

    @model_validator(mode="after")
    def _check(self) -> SleepStudyRules:
        for name, (lo, hi) in self.severity_bands.items():
            if not 0 <= lo < hi:
                raise ValueError(f"severity_bands {name}: need 0 <= low < high")
        return self


@cache
def load_sleep_study_rules() -> SleepStudyRules:
    """The validated ``sleep_study.yaml`` (shared, read-only)."""
    return SleepStudyRules.model_validate(load_data_yaml(_YAML))


def sleep_study_ahi(rng: np.random.Generator, severity: str) -> float:
    """The apnea-hypopnea index (events/h, one decimal) of the patient's study,
    uniform within the band of ``severity``: one draw from ``rng``."""
    lo, hi = load_sleep_study_rules().severity_bands[severity]
    value = lo + float(rng.random()) * (hi - lo)
    return min(round(value, 1), round(hi - 0.1, 1))


def _osa_severity(patient: Any) -> str | None:
    prefix = load_sleep_study_rules().condition_prefix
    for cond in getattr(patient, "chronic_conditions", None) or []:
        code = str(getattr(cond, "code", "") or "")
        severity = str(getattr(cond, "severity", "") or "")
        if code.startswith(prefix) and severity in load_sleep_study_rules().severity_bands:
            return severity
    return None


def sleep_study_result_order(
    patient: Any,
    encounter: Encounter,
    procedures: list[Any],
    performed_by: str,
    result_offset: timedelta,
    rng: np.random.Generator,
) -> tuple[Order, OrderResult] | None:
    """The AHI order and result for the study recorded by ``procedures`` in this
    visit, or None when the visit records no such study or the patient's OSA
    carries no known severity. The result is reported after the study ends; the
    AHI is drawn only for a visit that records the study."""
    rules = load_sleep_study_rules()
    study = next((p for p in procedures if str(p.procedure_id).endswith(f"-{rules.procedure_snomed}")), None)
    severity = _osa_severity(patient)
    if study is None or severity is None:
        return None
    order_id = f"ORD-{encounter.encounter_id}-SLEEP-{rules.analyte}"
    ahi = sleep_study_ahi(rng, severity)
    report_datetime: datetime = study.end_datetime + result_offset
    result = OrderResult(
        result_datetime=report_datetime,
        performed_by=performed_by,
        lab_name=rules.analyte,
        value=ahi,
        unit=_UNIT,
    )
    result.flag = "H" if ahi >= rules.abnormal_from else None
    order = Order(
        order_id=order_id,
        encounter_id=encounter.encounter_id,
        patient_id=patient.patient_id,
        order_type=OrderType.LAB,
        order_code=rules.analyte,
        display_name=rules.analyte,
        urgency="routine",
        clinical_intent=t("encounter_intent.sleep_study_result", "en", test=rules.analyte),
        clinical_intent_ja=t("encounter_intent.sleep_study_result", "ja", test=order_test_display(rules.analyte, "ja")),
        ordered_datetime=study.start_datetime,
        ordered_by=encounter.attending_physician_id,
        status=OrderStatus.RESULTED,
        result=result,
    )
    return order, result
