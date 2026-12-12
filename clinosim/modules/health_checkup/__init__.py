"""Japan health-checkup module (opt-in). It is switched on by the simulator setting
modules["health_checkup"] together with country JP, and is off by default so that the data stay
those of an acute-care hospital. As a post-records enricher it adds, for a selected subset of
patients, a one-day annual statutory health-checkup encounter, five checkup observations (BMI,
systolic and diastolic blood pressure, HbA1c and LDL cholesterol) and a health-checkup report
document stub. The narrative text is filled afterwards by the template narrative pass, and the FHIR
output is built by the JP-eCheckup builder in fhir_r4/documents/composition.py.
"""

from clinosim.modules.health_checkup.engine import (
    HEALTH_CHECKUP_SUBSET_RATE,
    enrich_health_checkup,
)

__all__ = ["enrich_health_checkup", "HEALTH_CHECKUP_SUBSET_RATE"]
