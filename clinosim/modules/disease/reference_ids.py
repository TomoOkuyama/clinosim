"""The disease ids the module ships a reference YAML for.

Lists file names only: nothing is loaded or validated, so the functions are safe
inside an import-time validator and never import ``protocol.py`` (heavy, and it
can sit in an import cycle). A caller that needs the loaded protocols uses
``clinosim.modules.disease.protocol``.
"""

from __future__ import annotations

from pathlib import Path

_HERE = Path(__file__).resolve().parent
_REF_DIR = _HERE / "reference_data"


def known_disease_ids() -> tuple[str, ...]:
    """Every disease id with a ``reference_data/<id>.yaml``, in file-name order."""
    return tuple(name.removesuffix(".yaml") for name in sorted(p.name for p in _REF_DIR.glob("*.yaml")))


def disease_yaml_path(disease_id: str) -> Path:
    """The reference YAML of ``disease_id`` (the file need not exist)."""
    return _REF_DIR / f"{disease_id}.yaml"
