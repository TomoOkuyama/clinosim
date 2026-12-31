"""Guards of the clinician guide (``docs/clinical/``).

The guide tells a physician or nurse which file holds the clinical content of
their area. It drifts when a file is renamed, when a disease is added without
being placed in a specialty, or when one language is edited alone. Three checks:

(a) every repository path the guide names in backticks exists;
(b) every inpatient disease and every ED or outpatient condition is named in
    ``specialties.md``;
(c) each page has a Japanese twin that names the same paths.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]
_GUIDE = _ROOT / "docs" / "clinical"
_DISEASE_DIR = _ROOT / "clinosim" / "modules" / "disease" / "reference_data"
_ENCOUNTER_DIR = _ROOT / "clinosim" / "modules" / "encounter" / "reference_data"

# A backticked token that is a whole repository path (no glob, no placeholder).
_PATH = re.compile(r"`((?:clinosim|docs|tests|scripts|\.github)/[A-Za-z0-9_./-]+|[A-Z_]+\.(?:ja\.)?md)`")

# Stems under the two reference_data directories that are deliberately not in
# the guide: none today. A file that is not a condition goes here with the
# reason. (The loaders read ``*.yaml`` of the directory itself, so the
# ``rules/`` subdirectory is not a condition and is outside the glob.)
_NOT_A_CONDITION: dict[str, str] = {}


def _pages() -> list[Path]:
    return sorted(p for p in _GUIDE.glob("*.md") if not p.name.endswith(".ja.md"))


def _paths(text: str) -> set[str]:
    # A Japanese page names ``x.ja.md`` where the English page names ``x.md``.
    return {m.group(1).replace(".ja.md", ".md") for m in _PATH.finditer(text)}


def _resolve(path: str) -> Path:
    return _ROOT / path


def test_guide_has_the_seven_pages() -> None:
    assert [p.name for p in _pages()] == [
        "README.md",
        "cross-cutting.md",
        "editing-and-checking.md",
        "nursing.md",
        "person-attributes.md",
        "specialties.md",
        "when-a-check-fails.md",
    ]


@pytest.mark.parametrize("page", [p.name for p in _pages()] + [p.name.replace(".md", ".ja.md") for p in _pages()])
def test_every_named_path_exists(page: str) -> None:
    missing = sorted(p for p in _paths((_GUIDE / page).read_text(encoding="utf-8")) if not _resolve(p).exists())
    assert not missing, f"docs/clinical/{page} names paths that do not exist: {missing}"


def _stems(directory: Path) -> set[str]:
    return {p.stem for p in directory.glob("*.yaml")} - set(_NOT_A_CONDITION)


@pytest.mark.parametrize(
    "directory",
    [_DISEASE_DIR, _ENCOUNTER_DIR],
    ids=["inpatient-disease", "ed-outpatient-condition"],
)
def test_every_condition_is_in_the_specialty_guide(directory: Path) -> None:
    text = (_GUIDE / "specialties.md").read_text(encoding="utf-8")
    named = {m.group(1) for m in re.finditer(r"`[^`]*?([A-Za-z0-9_]+)\.yaml`", text)}
    # A row may name several files of one folder as ``a.yaml`, `b.yaml``.
    named |= set(re.findall(r"([A-Za-z0-9_]+)\.yaml", text))
    missing = sorted(_stems(directory) - named)
    assert not missing, (
        f"conditions of {directory.relative_to(_ROOT)} that docs/clinical/specialties.md does not name: {missing}. "
        "Add each to the table of its specialty (and to specialties.ja.md)."
    )


@pytest.mark.parametrize("page", [p.name for p in _pages()])
def test_japanese_twin_names_the_same_paths(page: str) -> None:
    twin = _GUIDE / page.replace(".md", ".ja.md")
    assert twin.exists(), f"docs/clinical/{twin.name} is missing"
    english = _paths((_GUIDE / page).read_text(encoding="utf-8"))
    japanese = _paths(twin.read_text(encoding="utf-8"))
    assert english == japanese, (
        f"{page} and {twin.name} name different paths: only English {sorted(english - japanese)}, "
        f"only Japanese {sorted(japanese - english)}"
    )
