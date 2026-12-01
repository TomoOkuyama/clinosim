"""The one reader of the documents that guard tests require rows in (Issue #4357).

A pull request adds a table row (a specification rule, a shared-helpers
catalog entry) or an append-only README line as a fragment file in
``docs/design-guides/pending-rows/``; a periodic consolidation moves the
fragments into the documents. :func:`read_document` returns a document with
its pending fragments applied, so a guard that requires a row accepts it
either in the document or as a pending fragment. It is the reader of
``scripts/consolidate_spec_rows.py``, so the guards see exactly the text the
consolidation writes.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
_SCRIPT = ROOT / "scripts" / "consolidate_spec_rows.py"
_spec = importlib.util.spec_from_file_location("consolidate_spec_rows", _SCRIPT)
assert _spec is not None and _spec.loader is not None
consolidate_spec_rows = importlib.util.module_from_spec(_spec)
sys.modules.setdefault("consolidate_spec_rows", consolidate_spec_rows)
_spec.loader.exec_module(consolidate_spec_rows)


def read_document(path: Path) -> str:
    """The text of ``path`` (a document of this repository) with its pending fragments applied."""
    return str(consolidate_spec_rows.read_document(path, ROOT))
