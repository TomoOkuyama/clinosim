"""The list of decision points: the places where the simulation decides what happens to a person and an
attribute of that person can change the odds (falling ill, how severe, which course, where the person is
discharged to). It says, for each, which code decides, what the decision reads and which YAML a
clinician edits to change it.

The list is the code side of ``docs/design-guides/decision-points-spec.md``; a test keeps the two equal
and checks that every owner exists. A decision point whose ``reads`` is :data:`RISK_FACTORS` takes the
uniform ``risk_factors`` list (``risk_factors.py``); :data:`CONDITIONS` is a list of the condition
vocabulary under the key the disease protocols already use; :data:`OWN_TABLES` is a table or weights of
the decision point's own, which a new kind of factor cannot enter without code.

This module is a list of names and imports nothing from clinosim. See Issue #5361.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "CONDITIONS",
    "DECISION_POINTS",
    "OWN_TABLES",
    "RISK_FACTORS",
    "DecisionPoint",
    "decision_point",
]

RISK_FACTORS = "risk_factors"
"""The decision point reads a ``risk_factors`` list: ``{condition, multiplier}`` or ``{by, multipliers}``."""

CONDITIONS = "conditions"
"""The decision point reads a list of the condition vocabulary under a key of its own (``modifiers``,
``archetype_modifiers``, the ``risk_factors`` of a complication)."""

OWN_TABLES = "own_tables"
"""The decision point reads tables or weights of its own; a new kind of factor needs code there."""


@dataclass(frozen=True)
class DecisionPoint:
    """One decision point.

    ``owner`` is ``<module>:<function>``, the code that decides. ``facts`` is what a condition or a table is
    evaluated on. ``written_at`` is the file and key a contributor edits. ``normalization`` says whether the
    decision divides by what the factors are expected to multiply to, so that a factor moves the risk
    between people and leaves the overall rate where it was calibrated.
    """

    name: str
    decides: str
    owner: str
    facts: str
    written_at: str
    reads: str
    normalization: str


_DEMOGRAPHICS = "clinosim/locale/<country>/demographics.yaml"
_DISEASE = "clinosim/modules/disease/reference_data/<disease>.yaml"
_GATE = "clinosim/simulator/reference_data/discharge_gate.yaml"
_NONE = "none: a factor raises the overall rate"
_HISTORY_CENTRED = "the conditions read from the person's history are centred on their measured share"

DECISION_POINTS: tuple[DecisionPoint, ...] = (
    DecisionPoint(
        "chronic_prevalence",
        "which chronic conditions a person has when the population is created",
        "clinosim.modules.population.engine:_sample_chronic_conditions",
        "age, sex, BMI class, smoking status, alcohol use and the conditions already drawn",
        f"{_DEMOGRAPHICS}: chronic_prevalence, comorbidity_correlations, lifestyle_risk_multipliers",
        OWN_TABLES,
        "divides by the expected product of the multipliers for the age and sex",
    ),
    DecisionPoint(
        "chronic_onset",
        "whether a chronic condition, a complication of one or a step of its treatment starts in a year",
        "clinosim.modules.longitudinal.patterns.event:step",
        "the person in the year of the draw: the record, the age and the latent values (HbA1c, blood pressure, ...)",
        "clinosim/locale/shared/longitudinal/<kind>/<event>.yaml: risk_factors",
        RISK_FACTORS,
        "a by line with keeps_overall_rate is divided by the multiplier expected from the country's table of the "
        "attribute for the sex and age; any other line raises the overall rate",
    ),
    DecisionPoint(
        "acute_incidence",
        "whether an acute disease or an injury starts in a month",
        "clinosim.modules.population.engine:_disease_event",
        "one person record",
        f"{_DEMOGRAPHICS}: disease_incidence.<disease>.risk_factors",
        RISK_FACTORS,
        "a line with keeps_overall_rate is divided by its mean over the people of the same age band and sex; "
        "any other line raises the overall rate",
    ),
    DecisionPoint(
        "care_seeking",
        "whether an onset brings the person to the hospital",
        "clinosim.modules.population.engine:_disease_event",
        "the severity drawn for the onset, the person's care-seeking threshold and age",
        f"{_DEMOGRAPHICS}: care_seeking, disease_incidence.<disease>.hospitalization_threshold_modifier",
        OWN_TABLES,
        _NONE,
    ),
    DecisionPoint(
        "severity",
        "how severe an onset is",
        "clinosim.modules.disease.severity:sample_severity",
        "one person record",
        f"{_DISEASE}: severity.modifiers[].condition",
        CONDITIONS,
        _HISTORY_CENTRED,
    ),
    DecisionPoint(
        "course_archetype",
        "which course a stay follows (smooth recovery, slow response, deterioration, ...)",
        "clinosim.modules.clinical_course.engine:sample_archetype",
        "the physiological profile, the patient and the day of the admission",
        f"{_DISEASE}: archetype_modifiers[].condition",
        CONDITIONS,
        "the conditions the record decides at admission are centred on their expected share",
    ),
    DecisionPoint(
        "complication",
        "whether a complication starts on a day of a stay",
        "clinosim.modules.clinical_course.engine:_evaluate_risk_condition",
        "the state of the day, the patient, the day of the stay, the severity and the stay so far",
        f"{_DISEASE}: complications[].risk_factors[].condition",
        CONDITIONS,
        _HISTORY_CENTRED,
    ),
    DecisionPoint(
        "in_hospital_mortality",
        "whether a patient dies on a day of a stay",
        "clinosim.simulator.discharge_gate:_evaluate_mortality",
        "age, the worst consciousness and oxygenation of the stay, the disease's mortality rate",
        f"{_GATE}: mortality",
        OWN_TABLES,
        "divides the state multiplier by its average over the disease's severity mix",
    ),
    DecisionPoint(
        "discharge_destination",
        "whether a patient is discharged to a facility instead of home",
        "clinosim.simulator.discharge_gate:facility_discharge_probability",
        "age, the Barthel index at discharge and the marital status",
        "clinosim/locale/<country>/care_practice.yaml: discharge_facility",
        OWN_TABLES,
        "divides by the expected product of the weights of the age band",
    ),
    DecisionPoint(
        "readmission",
        "whether a discharged patient is readmitted within 30 days",
        "clinosim.simulator.discharge_gate:_evaluate_readmission",
        "age, the inflammation at discharge and whether a diagnosis was missed",
        f"{_GATE}: readmission",
        OWN_TABLES,
        _NONE,
    ),
    DecisionPoint(
        "community_mortality",
        "whether a person dies outside the hospital in a year",
        "clinosim.modules.population.mortality:annual_death_probability",
        "age, sex and the problem list (a mortality ratio per condition)",
        "clinosim/locale/shared/condition_mortality_smr.yaml",
        OWN_TABLES,
        "divides by the mean ratio of the people of the same age band and sex",
    ),
    DecisionPoint(
        "ed_visit_condition",
        "which condition an emergency visit that does not end in an admission is for",
        "clinosim.simulator.phases._ed_slot:_ed_condition_weight",
        "age, the month, the problem list and the occupation",
        f"{_DEMOGRAPHICS}: occupation_risk_multipliers; clinosim/modules/encounter/reference_data/<condition>.yaml",
        OWN_TABLES,
        "the weights of one visit are relative to each other; a condition that needs a chronic condition is "
        "divided by the share of residents who have it",
    ),
    DecisionPoint(
        "adl_ceiling",
        "the highest score an item of the Barthel index can reach during a stay",
        "clinosim.simulator.adl_ceiling:barthel_item_caps",
        "the stage of a chronic condition of the patient",
        "clinosim/simulator/reference_data/adl_functional_ceilings.yaml",
        OWN_TABLES,
        "not a draw",
    ),
)
"""Every decision point, in the order a person meets them."""

_BY_NAME = {point.name: point for point in DECISION_POINTS}


def decision_point(name: str) -> DecisionPoint:
    """The decision point ``name``; an unregistered name raises ``KeyError`` with the registered ones."""
    try:
        return _BY_NAME[name]
    except KeyError:
        raise KeyError(f"{name!r} is not a registered decision point ({sorted(_BY_NAME)})") from None
