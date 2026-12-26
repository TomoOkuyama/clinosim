"""Registry isolation for the plug-in contract test.

The test body imports from ``clinosim.api`` only; this fixture is the one place that
reaches into the internal registries, to undo what the test registers (the enricher
registry is already isolated by ``tests/conftest.py``).
"""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _isolate_plugin_registries():
    from clinosim.modules.output import adapter
    from clinosim.modules.output.fhir_r4 import builder

    builders = list(builder._BUNDLE_BUILDERS)
    # Load the built-in adapters before the snapshot: restoring an empty one would leave the registry empty for the
    # test files that follow in the same worker.
    adapter.available_formats()
    adapters = dict(adapter._ADAPTERS)
    yield
    builder._BUNDLE_BUILDERS[:] = builders
    adapter._ADAPTERS.clear()
    adapter._ADAPTERS.update(adapters)
