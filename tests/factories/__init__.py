"""Shared builders for tests (Issue #4591).

``build_stay`` runs a forced stay and fails loudly when the path the test needs
did not fire; ``build_record`` makes a minimal ``CIFPatientRecord``. The
``stay_factory`` and ``record_factory`` fixtures of ``tests/conftest.py`` wrap
them. The builders are named ``build_*`` because the layout ratchet counts local
``_stay`` / ``_record`` / ``_patient`` helpers.
"""

from tests.factories.records import build_record
from tests.factories.stays import build_stay

__all__ = ["build_record", "build_stay"]
