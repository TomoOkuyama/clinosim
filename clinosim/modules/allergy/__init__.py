"""Allergy module: samples each patient's allergies (by age and sex) and stores them on the patient
profile. It sets the allergy list of every generated patient.

Background: AD-55.

Patient allergy sampling、PatientProfile.allergies に populate。
POST_POPULATION enricher、age/sex-driven prevalence sampling。
"""

from __future__ import annotations

from clinosim.types.allergy import Allergy, AllergyReaction

__all__ = ["Allergy", "AllergyReaction"]
