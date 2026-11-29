"""Record invariants over CIF (Issue #3983): the place for "my rule holds for every patient".

Each family module registers its checks in ``registry`` on import; import a new
family here. ``python -m tests.invariants`` runs every invariant over the
forced-scenario corpus and a US and a JP cohort and compares the violation
totals with the shrink-only baseline ``baseline.json``.
"""

from tests.invariants import labs, medication, reports, temporal  # noqa: F401  (registration on import)
