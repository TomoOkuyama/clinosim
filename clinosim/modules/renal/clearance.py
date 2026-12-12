"""The one Cockcroft-Gault creatinine-clearance formula (an estimate of kidney filtration from age,
weight and creatinine). Each caller passes its own coefficients and edge policy, so the antibiotic
and anticoagulant renal dose and the venous thromboembolism prophylaxis dose keep their values. It
is pure and draws no random number, and it sets the renal dose decisions of generated orders.

The one Cockcroft-Gault creatinine-clearance formula (Issue #4136).

Every caller passes its own coefficients and edge policy, so the callers keep
the values they had before the formula was shared: the antibiotic and
anticoagulant renal dose (``renal_antibiotic_dose.creatinine_clearance``,
coefficients in ``reference_data/renal_antibiotic_dosing.yaml``, ``guard=True``)
and the VTE prophylaxis dose (``prophylaxis.engine``, coefficients in
``prophylaxis/reference_data/prophylaxis_rules.yaml``, ``guard=False``). The
age, weight and creatinine a caller passes, and what it does with the value,
stay the caller's (``docs/design-guides/medication-lifecycle-spec.md``).
Pure and RNG-free; imports nothing from another module.
"""

from __future__ import annotations


def cockcroft_gault(
    age_years: float,
    weight_kg: float,
    creatinine_mg_dl: float,
    sex: str,
    *,
    age_base: float,
    denominator: float,
    female_factor: float,
    guard: bool,
) -> float | None:
    """Cockcroft-Gault creatinine clearance (mL/min):
    ``(age_base - age) x weight / (denominator x creatinine)``, times
    ``female_factor`` when ``sex`` starts with "F" (any case).

    Args:
        age_years: the age the caller chose (fractional or completed years).
        weight_kg: the body weight the caller chose.
        creatinine_mg_dl: the serum creatinine the caller chose.
        sex: the patient's sex as a string.
        age_base: the age term of the equation (140 in the source equation).
        denominator: the divisor term (72 in the source equation).
        female_factor: the factor applied for a female patient.
        guard: ``True`` returns ``None`` when the inputs cannot give a
            clearance (a weight or creatinine that is not positive, an age at
            or above ``age_base``); ``False`` evaluates the arithmetic as it
            is (a non-positive or infinite value, or ``ZeroDivisionError``
            for a zero creatinine), for a caller that excludes those inputs
            itself.

    The operation order is fixed (product of the age term and the weight,
    divided by the product of the denominator and the creatinine, then the
    female factor), so a caller's float result does not depend on which
    caller computes it.
    """
    if guard and (weight_kg <= 0 or creatinine_mg_dl <= 0 or age_years >= age_base):
        return None
    crcl = (age_base - age_years) * weight_kg / (denominator * creatinine_mg_dl)
    return crcl * female_factor if str(sex or "").upper().startswith("F") else crcl
