"""Metabolic module: conditions derived from body-mass index (BMI), namely the obesity sub-codes (E66)
and metabolic syndrome (E88.81). They are derived from the person's BMI and the chronic conditions
already sampled, not drawn separately. It sets these diagnoses on the generated patients.

Metabolic module (Issue #1137 cluster 2).

BMI-derived chronic conditions (E66 obesity sub-codes) and metabolic
syndrome derivation (E88.81) land here, split out of the shared
``demographics.yaml:chronic_prevalence`` sampling path so a
Bernoulli draw is never involved in deriving a condition that is a
deterministic function of ``PersonRecord.bmi`` plus the already-
sampled chronic condition set.
"""

from clinosim.modules.metabolic.engine import (
    e66_bmi_enricher,
    e88_81_syndrome_enricher,
    g47_30_osa_enricher,
    k76_0_nafld_enricher,
)

__all__ = [
    "e66_bmi_enricher",
    "e88_81_syndrome_enricher",
    "g47_30_osa_enricher",
    "k76_0_nafld_enricher",
]
