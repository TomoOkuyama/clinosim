"""Record invariants over CIF (Issue #3983): the place for "my rule holds for every patient".

Each family module registers its checks in ``registry`` on import. A new rule
is a module of its own in ``rules/``, discovered below without a list to edit
(Issue #4401). ``python -m tests.invariants`` runs every invariant over the
forced-scenario corpus and a US and a JP cohort and compares the violation
totals with the shrink-only baseline ``baseline.json``.
"""

from tests.invariants import labs, medication, registry, reports, temporal  # noqa: F401  (registration on import)

registry.load_rule_modules()
