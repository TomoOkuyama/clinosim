"""Data YAML conventions (code-mapping spec §3.1, §3.2; Issue #2465).

Every data YAML under ``clinosim/codes/data``, ``clinosim/locale/shared`` and
``clinosim/locale/<cc>/code_mapping_*.yaml`` starts with a ``metadata`` block
whose ``kind`` is one of the specification's kinds, and the kind belongs where
the file lives. Data YAML is parsed by ``clinosim.datafiles``; only configuration and
input files are parsed directly.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

import clinosim
from clinosim.datafiles import DATA_KINDS, data_metadata, load_data_yaml

pytestmark = pytest.mark.unit

_ROOT = Path(clinosim.__file__).parent
_FILES = sorted(
    [
        *_ROOT.glob("codes/data/*.yaml"),
        *_ROOT.glob("locale/shared/*.yaml"),
        *_ROOT.glob("locale/*/code_mapping_*.yaml"),
        *_ROOT.glob("**/reference_data/*.yaml"),
    ]
)
_CODES_KINDS = {"code_system", "map", "crosswalk", "catalog", "value_set"}
# `reference` in locale/shared: country and clinical defaults the locale layer
# serves through its loaders (spec §3.2, Issue #2495).
_LOCALE_KINDS = {"display_table", "translation_table", "phrase_catalog", "reference"}


# Files that parse YAML that is not data YAML — user configuration, dataset
# presets, LLM prompt templates and paths passed in by the caller — with the
# number of parses (Issue #2494). Data YAML goes through clinosim.datafiles;
# `locale/i18n.py` keeps its duplicate-key-strict parser and strips the header
# itself.
_DIRECT_PARSES = {
    "dataset/__init__.py": 1,  # dataset preset spec
    "determinism.py": 1,  # determinism configuration
    "simulator/fhir_load.py": 1,  # `clinosim load` configuration
    "modules/document/narrative/semantic_check.py": 1,  # a narrative file passed in by the caller
    "modules/healthcare_system/loader.py": 1,  # healthcare-system configuration
    "modules/llm_service/factory.py": 1,  # LLM service configuration
    "modules/llm_service/prompt_registry.py": 1,  # LLM prompt templates
    "types/config.py": 1,  # simulation configuration
}


def _rel(path: Path) -> str:
    return path.relative_to(_ROOT).as_posix()


@pytest.mark.parametrize("path", _FILES, ids=_rel)
def test_every_data_yaml_has_a_kind(path: Path) -> None:
    assert data_metadata(path).get("kind") in DATA_KINDS


@pytest.mark.parametrize("path", _FILES, ids=_rel)
def test_the_kind_belongs_where_the_file_lives(path: Path) -> None:
    rel, kind = _rel(path), data_metadata(path)["kind"]
    if "/reference_data/" in rel:
        # Disease and encounter protocols, and module reference data (Issue #2500).
        protocol = rel.startswith(("modules/disease/", "modules/encounter/"))
        assert kind == ("protocol" if protocol else "reference"), (rel, kind)
    elif rel.startswith("codes/data/"):
        assert kind in _CODES_KINDS, (rel, kind)
    elif "/code_mapping_" in rel:
        assert kind == "country_mapping", (rel, kind)
    else:
        assert kind in _LOCALE_KINDS, (rel, kind)


def test_metadata_is_not_a_section() -> None:
    assert all("metadata" not in load_data_yaml(p) for p in _FILES)


def _direct_parses() -> dict[str, int]:
    found: dict[str, int] = {}
    for path in sorted(_ROOT.rglob("*.py")):
        rel = _rel(path)
        if rel in ("datafiles.py", "locale/i18n.py"):
            continue
        n = sum(
            1
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in ("safe_load", "load")
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "yaml"
        )
        if n:
            found[rel] = n
    return found


def test_no_new_direct_yaml_parse() -> None:
    found = _direct_parses()
    grown = {f: (n, _DIRECT_PARSES.get(f, 0)) for f, n in found.items() if n > _DIRECT_PARSES.get(f, 0)}
    assert not grown, f"parse data YAML with clinosim.datafiles (found, pinned): {grown}"


def test_direct_parse_ratchet_shrinks() -> None:
    found = _direct_parses()
    stale = {f: (found.get(f, 0), n) for f, n in _DIRECT_PARSES.items() if found.get(f, 0) < n}
    assert not stale, f"fewer direct parses than pinned — lower the entry (found, pinned): {stale}"


def _language_suffixed_keys(node: object, path: str = "") -> list[str]:
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if isinstance(key, str) and key.endswith(("_en", "_ja")):
                found.append(f"{path}.{key}")
            found += _language_suffixed_keys(value, f"{path}.{key}")
    elif isinstance(node, list):
        for i, value in enumerate(node):
            found += _language_suffixed_keys(value, f"{path}[{i}]")
    return found


def test_no_language_suffixed_key_in_any_data_yaml() -> None:
    """Translatable text is a language map, never a `<field>_<lang>` key
    (spec §3.1 rule 4; META #2475)."""
    offenders = {
        _rel(p): keys for p in sorted(_ROOT.rglob("*.yaml")) if (keys := _language_suffixed_keys(load_data_yaml(p)))
    }
    assert not offenders, offenders


# --- metadata.sources (Issue #4498, configuration spec §2) ---


def _write(tmp_path: Path, sources: str) -> Path:
    path = tmp_path / "f.yaml"
    path.write_text(f"metadata:\n  kind: reference\n  sources:\n{sources}\nx: 1\n", encoding="utf-8")
    return path


_GOOD = (
    "    - {id: a, kind: guideline, title: T, version: '2020', read_date: 2026-12-01, url: 'https://x'}\n"
    "    - {id: b, kind: other, title: U}"
)


def test_valid_sources_load(tmp_path: Path) -> None:
    path = _write(tmp_path, _GOOD)
    assert [s["id"] for s in data_metadata(path)["sources"]] == ["a", "b"]
    assert load_data_yaml(path) == {"x": 1}


@pytest.mark.parametrize(
    "sources",
    [
        "    - {id: a, kind: guideline, title: T, page: 3}",  # unknown key
        "    - {id: a, kind: blog, title: T}",  # kind outside the vocabulary
        "    - {id: a, kind: paper}",  # missing title
        "    - free text",  # the old free-text list form
        "    - {id: a, kind: paper, title: T}\n    - {id: a, kind: paper, title: U}",  # duplicate id
    ],
)
def test_invalid_sources_fail_naming_the_file(tmp_path: Path, sources: str) -> None:
    path = _write(tmp_path, sources)
    for read in (data_metadata, load_data_yaml):
        with pytest.raises(ValueError, match="f.yaml"):
            read(path)


def test_free_text_source_stays_accepted(tmp_path: Path) -> None:
    path = tmp_path / "f.yaml"
    path.write_text("metadata:\n  kind: reference\n  source: clinosim\nx: 1\n", encoding="utf-8")
    assert data_metadata(path)["source"] == "clinosim"


def test_every_data_yaml_under_clinosim_has_valid_sources() -> None:
    for path in sorted(_ROOT.rglob("*.yaml")):
        data_metadata(path)


def test_anthropometric_reference_sources_are_converted() -> None:
    meta = data_metadata(_ROOT / "modules/population/reference_data/anthropometric_reference.yaml")
    assert len(meta["sources"]) == 7
    assert all(isinstance(s, dict) for s in meta["sources"])
