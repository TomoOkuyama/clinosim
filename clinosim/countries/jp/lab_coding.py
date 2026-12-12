"""Chooses how a laboratory result is coded in Japan: an analyte that the JP-CLINS profile has a slice
for gets the JLAC10 code, any other analyte gets the uncoded slice. It affects the code of lab
Observations in the Japanese FHIR output.

Country algorithms are registered by name and selected by the country profile (Issue #3144).

An analyte JP-CLINS slices (``ANALYTE_TO_SLICE_NAME``) is coded CoreLabo
JLAC10; any other — known-uncoded or unrecognised — takes the Uncoded slice
(safe fallback; the completeness unit test guards against silent takedowns of
known analytes). The strategies themselves are in
``clinosim/modules/output/fhir_r4/labs/coding_strategy.py``.
"""

from __future__ import annotations

from clinosim.country_profile import register_implementation
from clinosim.fired_counters import count
from clinosim.modules.output.fhir_r4.labs.coding_strategy import ANALYTE_TO_SLICE_NAME, LabCodingKind


@register_implementation("lab_coding", "jp_clins")
def jp_clins_lab_coding(lab_name: str) -> LabCodingKind:
    """``CORELABO_JLAC10`` for a sliced analyte, else ``UNCODED``."""
    if lab_name in ANALYTE_TO_SLICE_NAME:
        count("lab_coding.jp_clins.sliced")
        return LabCodingKind.CORELABO_JLAC10
    count("lab_coding.jp_clins.uncoded")
    return LabCodingKind.UNCODED
