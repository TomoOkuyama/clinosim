"""Gives readable names to the SNOMED CT codes that decision logic and emitters compare against, so a
bare code number is not repeated in the code. It affects which SNOMED CT concepts appear in the
generated FHIR output.

The names replace bare SNOMED CT code literals in comparisons (Issue #2290).

Bare SNOMED literals in comparisons hide what they mean; these names make the
check readable and keep one definition per concept. Each code is registered
in ``codes/data/snomed-ct.yaml`` with its English and Japanese display
(verified against tx.fhir.org ``$lookup``).
"""

from __future__ import annotations

# ProcedureRecord.category_code
SURGICAL_PROCEDURE = "387713003"

# ProcedureRecord.outcome_code
PROCEDURE_PARTIALLY_SUCCESSFUL = "385670004"
PROCEDURE_UNSUCCESSFUL = "385671000"
PROCEDURE_CATEGORY_THERAPEUTIC = "277132007"

# DiagnosticReport.conclusionCode
FINDING_NORMAL = "17621005"
FINDING_ABNORMAL = "263654008"

# Organism Observation value of a negative culture (Issue #2660)
NO_GROWTH = "264868006"

# National Early Warning Score (assessment scale), coding the NEWS2 total (Issue #2644)
NEWS2_SCALE = "1287358002"
