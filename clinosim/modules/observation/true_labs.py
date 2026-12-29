"""Provides a patient's true lab values to every encounter kind and the medication-monitoring
enricher, and reports a resulted eGFR (estimated kidney filtration rate) as the country's equation
applied to the creatinine measured with it. It draws no random number and sets the lab values of
the generated data.

The one place every encounter kind (inpatient daily loop, ED, outpatient,
unknown condition) and the medication-monitoring enricher take a patient's
true lab values from (``patient_true_labs``), and the one rule that reports a
resulted eGFR as the country's equation on the creatinine measured with it
(``relate_egfr_to_creatinine``). Moved from ``clinosim/simulator/lab_pipeline.py``
(Issue #4143) so that a domain module needs no simulator import to derive labs.

Neither function draws a random number; the fired counters
(``clinosim.fired_counters``) they add draw from no random stream.

See Issue #2521, #3019.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from clinosim.codes.valuesets import has_condition
from clinosim.countries import country_code
from clinosim.fired_counters import count
from clinosim.modules.observation.engine import canonical_lab_name, determine_flag, round_to_precision
from clinosim.modules.physiology.chronic_bnp import chronic_bnp_level
from clinosim.modules.physiology.egfr import estimated_gfr
from clinosim.modules.physiology.engine import derive_lab_values, hba1c_latent_at, ldl_latent_at
from clinosim.types.encounter import Order, OrderResult, OrderStatus


def patient_true_labs(
    state: Any,
    patient: Any,
    at: datetime,
    flags: dict[str, Any],
    *,
    hour: int | None = None,
    sao2_pct: float | None = None,
) -> dict[str, float]:
    """True lab values of ``patient`` in physiological ``state`` at ``at``:
    the one call every encounter kind uses (inpatient daily loop, ED,
    outpatient, unknown condition; Issue #2521). ``flags`` are the scenario
    and medication flags (``scenario_flags_from_protocol`` +
    ``medication_flags_from_context``); ``hour`` drives circadian analytes
    when the caller samples at a known time. ``sao2_pct`` is the saturation on
    oxygen when the patient is on oxygen at ``at`` (the blood-gas pO2 follows it,
    Issue #3649). Draws no randomness."""
    count("observation.true_labs.derived")
    kwargs: dict[str, Any] = {"hour": hour} if hour is not None else {}
    if sao2_pct is not None:
        kwargs["sao2_pct"] = sao2_pct
    if flags.get("on_warfarin"):
        kwargs["warfarin_target"] = _warfarin_target(patient)
    labs = derive_lab_values(
        state,
        sex=patient.sex,
        age=patient.age,
        has_diabetes=has_condition(patient, "diabetes"),
        has_dyslipidemia=has_condition(patient, "dyslipidemia"),
        hba1c_latent=hba1c_latent_at(patient, at),
        ldl_latent=ldl_latent_at(patient, at),
        # Issue #5327: a person with chronic heart failure keeps the BNP of the NYHA class.
        chronic_bnp=chronic_bnp_level(getattr(patient, "chronic_conditions", None)),
        **kwargs,
        **flags,
    )
    # Issue #3019: eGFR is the country's equation on the creatinine (none for
    # a child younger than every equation covers).
    egfr = _patient_egfr(labs["Creatinine"], patient)
    if egfr is None:
        labs.pop("eGFR", None)
    else:
        labs["eGFR"] = egfr
    return labs


def _warfarin_target(patient: Any) -> float | None:
    """The INR a patient on warfarin is managed to (Issue #5141): the middle of the therapeutic
    range of the patient's country, age and anticoagulation indication (the same row the reading's
    reference range and the evaluation read), or ``None`` when the country lists no range."""
    from clinosim.modules.observation.engine import anticoagulation_indication, therapeutic_range

    indication = anticoagulation_indication([], getattr(patient, "chronic_conditions", None) or [])
    found = therapeutic_range(
        "PT_INR",
        country_code(_patient_country(patient)),
        medications=["warfarin"],
        age=getattr(patient, "age", None),
        indication=indication,
    )
    return None if found is None else (found[0] + found[1]) / 2


def _patient_country(patient: Any) -> str:
    return str(getattr(getattr(patient, "address", None), "country", "") or "US")


def _patient_egfr(creatinine: float, patient: Any) -> float | None:
    return estimated_gfr(
        creatinine,
        int(getattr(patient, "age", 0) or 0),
        str(getattr(patient, "sex", "") or ""),
        getattr(patient, "height_cm", None),
        _patient_country(patient),
    )


_EGFR = "eGFR"
_CREATININE = "Creatinine"


def relate_egfr_to_creatinine(orders: list[Order], patient: Any, country: str) -> list[OrderResult]:
    """Report each resulted eGFR order as the country's equation on the
    creatinine measured with it (Issue #3019): the creatinine result of
    ``orders`` closest in time (the eGFR's own noise draw is made as before
    and only its value replaced, so no stream moves). Without a creatinine in
    ``orders`` the eGFR keeps its value — the equation on the true
    creatinine. A patient younger than every equation covers gets no eGFR:
    the order is cancelled. Returns the dropped results, for callers that
    also keep a result list."""
    creatinine = [
        o.result
        for o in orders
        if o.result is not None
        and canonical_lab_name(o.result.lab_name or o.display_name) == _CREATININE
        and isinstance(o.result.value, (int, float))
    ]
    dropped: list[OrderResult] = []
    for order in orders:
        result = order.result
        if result is None or canonical_lab_name(result.lab_name or order.display_name) != _EGFR:
            continue
        if not isinstance(result.value, (int, float)):
            continue
        if creatinine:
            nearest = min(creatinine, key=lambda r: abs((r.result_datetime - result.result_datetime).total_seconds()))
            value = _patient_egfr(float(nearest.value), patient)  # type: ignore[arg-type]
        else:
            value = _patient_egfr(1.0, patient)
            value = None if value is None else float(result.value)
        if value is None:
            count("observation.egfr.cancelled")
            dropped.append(result)
            order.result = None
            order.status = OrderStatus.CANCELLED
            continue
        count("observation.egfr.related")
        result.value = round_to_precision(_EGFR, value)
        result.flag = determine_flag(
            _EGFR, result.value, sex=patient.sex, country=country_code(country), age=patient.age
        )
    return dropped
