"""Names the sets of diseases that are routed as emergencies (Encounter priority EM) and that need
critical monitoring (vital signs every one to two hours). Each set is read from the traits of the
disease protocols. It sets the encounter priority and vital-sign frequency of generated stays.

Canonical acuity-tier disease sets (Issues #563, #4499).

Two related but distinct clinical routings:

* **EMERGENCY_PRIORITY_DISEASES** — `Encounter.priority = "EM"`
* **CRITICAL_MONITORING_DISEASES** — q1-2h vital-sign sampling

Since Issue #4499 they are not written here: each is the set of diseases whose
protocol YAML sets the trait (`traits.emergency_priority`,
`traits.critical_monitoring_days`, `disease/traits.py`), so a new disease sets
the trait in its YAML and no core code changes. The names are kept for their
readers (`simulator/inpatient.py`); the protocols are loaded on the first use
of a set, not at import.

The neurosurgical-emergency invasive-line rule (hemorrhagic stroke,
subdural hematoma) is a row of `procedure/reference_data/procedure_rules.yaml`
(Issue #2525).

The two traits almost always move together: Issue #563 found
``subdural_hematoma`` with priority EM but sampled q4h instead of q1-2h.
Setting or removing either trait is a data-quality change, not a refactor.
"""

from __future__ import annotations

from collections.abc import Set

from clinosim.modules.disease.traits import DiseasesWithTrait

EMERGENCY_PRIORITY_DISEASES: Set[str] = DiseasesWithTrait("emergency_priority")
"""Diseases mapping to ``Encounter.priority = 'EM'`` in the inpatient path
(``clinosim/simulator/inpatient.py``): the protocols with
``traits.emergency_priority``."""

CRITICAL_MONITORING_DISEASES: Set[str] = DiseasesWithTrait("critical_monitoring_days")
"""Diseases triggering q1-2h vital signs in the first days (versus q4h for
unstable-but-not-critical, q6h routine): the protocols with
``traits.critical_monitoring_days``. The vital-sign pipeline reads the trait
itself (``disease.traits.traits_of``)."""
