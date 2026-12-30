"""Clinical code systems — international standards with multilingual display.

This module provides a unified lookup interface for clinical code systems:
- ICD-10-CM (US diagnoses)
- ICD-10 (WHO/JP diagnoses)
- LOINC (lab tests, vitals)
- SNOMED CT (clinical findings, procedures)
- RxNorm (US drugs)
- CPT (US procedures)
- JLAC10 (JP labs)
- YJ (JP drug codes)
- K-codes (JP procedures)

Design principle: CIF stores codes only (no display text). At output time
(FHIR, HL7v2, CSV, etc.), display text is resolved via this module in the
desired language.

Unlike locale/, this module is NOT locale-scoped. Code systems are
international standards; translations are one of the code's attributes.
"""

from clinosim.codes.jlac10 import jlac10_display, jp_clins_lab_system
from clinosim.codes.loader import (
    ENGLISH_ONLY_SYSTEM_PREFIXES,
    CodeSystem,
    code_exists,
    code_system,
    data_table,
    display,
    get_system_uri,
    is_english_only_system,
    load_slug_to_code,
    lookup,
    slug_sex_to_code,
    system_key_for,
    system_key_for_uri,
    system_keys,
    withholds_coding_display,
)
from clinosim.codes.valuesets import has_icd_prefix

__all__ = [
    "jlac10_display",
    "jp_clins_lab_system",
    "ENGLISH_ONLY_SYSTEM_PREFIXES",
    "is_english_only_system",
    "withholds_coding_display",
    "CodeSystem",
    "code_exists",
    "code_system",
    "data_table",
    "display",
    "get_system_uri",
    "has_icd_prefix",
    "lookup",
    "slug_sex_to_code",
    "load_slug_to_code",
    "system_key_for",
    "system_key_for_uri",
    "system_keys",
]
