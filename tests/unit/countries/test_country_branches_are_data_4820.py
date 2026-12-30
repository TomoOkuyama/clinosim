"""Country decisions are data: profile families, features and the few kept branches.

``docs/design-guides/country-profile-spec.md`` section 5 allows a branch on the
country only where the country has behaviour no data can express. This test
makes that list closed: a new country or language comparison in ``clinosim/``
(a call of ``is_jp`` / ``is_us``, or ``== "JP"`` / ``== "ja"`` and the like)
fails here unless it is added to ``KEPT_BRANCHES`` with the reason it is
genuinely country-specific. It also checks that the FHIR profile families are
declared as data and that every family or feature name written in code exists.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from pydantic import ValidationError

import clinosim.country_profile as cp
from clinosim.codes.sources import source
from clinosim.country_profile import (
    CountryProfile,
    ProfileFamily,
    country_profile,
    load_fhir_profile_families,
    load_profile_data,
)
from tests.unit import code_data_separation as scan

pytestmark = pytest.mark.unit

# file (relative to clinosim/) :: enclosing function -> why the branch stays.
KEPT_BRANCHES: dict[str, str] = {
    "eval/axes/locale.py::run": (
        "the locale axis is a set of checks written for the Japan and US output conventions; a country with its own "
        "conventions needs its own checks, there is no data that selects them"
    ),
    "locale/localized.py::localized_field": (
        "English is the language every record carries, so the fallback rule compares the language with 'en'; "
        "it is the language fallback, not a country decision"
    ),
    "modules/immunization/enricher.py::_synthesize_vaccination_encounter": (
        "the Encounter record has a Japanese chief-complaint slot that only a Japan-output run fills; a per-language "
        "map is a data-model change of its own"
    ),
    "modules/output/fhir_r4/labs/coding_package.py::EcsRuntimePackage._ensure_loaded._walk": (
        "'ja' is the language code the JP-CLINS CodeSystem uses on a designation: package content, not a country"
    ),
}

_CLINOSIM = Path(scan.__file__).resolve().parents[2] / "clinosim"


def _branches() -> set[str]:
    found: set[str] = set()
    for path in sorted(_CLINOSIM.rglob("*.py")):
        rel = path.relative_to(_CLINOSIM).as_posix()
        if scan.counts_branches(rel):
            found.update(f"{rel}::{qual}" for _, qual in scan._branch_nodes(path.read_text(encoding="utf-8")))
    return found


def test_every_country_branch_is_listed_with_a_reason() -> None:
    found = _branches()
    new = sorted(found - set(KEPT_BRANCHES))
    stale = sorted(set(KEPT_BRANCHES) - found)
    assert not new, (
        "a country / language comparison was added outside clinosim/countries/: read the value from the country "
        "profile (profile.uses / profile.has_feature / profile.implementation / supported_countries) or YAML; "
        f"if it is genuinely country-specific behaviour, add it to KEPT_BRANCHES with the reason: {new}"
    )
    assert not stale, f"KEPT_BRANCHES lists a branch that no longer exists: {stale}"


def _literal_calls(method: str) -> set[str]:
    names: set[str] = set()
    for path in _CLINOSIM.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == method
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                names.add(node.args[0].value)
    return names


def test_family_names_written_in_code_are_declared() -> None:
    families = set(load_fhir_profile_families())
    used = _literal_calls("uses")
    assert used <= families, sorted(used - families)


def test_feature_names_written_in_code_are_declared() -> None:
    declared = set(country_profile("US").features)
    assert _literal_calls("feature") <= declared


def test_families_name_a_manifest_source_and_an_existing_registry() -> None:
    for name, family in load_fhir_profile_families().items():
        assert source(family.source).handling == "fetched-package", name
        if family.registry:
            assert (_CLINOSIM / "codes" / "data" / f"{family.registry}.yaml").is_file(), name


def test_each_country_uses_only_families_published_for_it() -> None:
    for code in cp.supported_countries():
        for name in country_profile(code).fhir_profiles:
            countries = source(load_fhir_profile_families()[name].source).countries
            assert "*" in countries or code.lower() in countries, (code, name)


def test_a_family_not_published_for_the_country_is_rejected() -> None:
    data = load_profile_data("US")
    data["fhir_profiles"] = ["jp_core"]
    with pytest.raises(ValidationError, match="published for"):
        CountryProfile.model_validate(data)


def test_the_family_model_forbids_unknown_keys() -> None:
    with pytest.raises(ValidationError):
        ProfileFamily.model_validate({"source": "us-core", "registry": None, "colour": "red"})


def _families_file(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "fhir_profile_families.yaml"
    path.write_text("families:\n" + body, encoding="utf-8")
    return path


@pytest.fixture
def families_file(monkeypatch: pytest.MonkeyPatch):
    def use(path: Path) -> None:
        monkeypatch.setattr(cp, "_FAMILIES", path)
        load_fhir_profile_families.cache_clear()

    yield use
    load_fhir_profile_families.cache_clear()


def test_a_new_family_is_added_with_data_only(tmp_path: Path, families_file) -> None:
    body = "  us_core:\n    source: us-core\n    registry: fhir-profiles-us-core\n  xx_core:\n    source: us-core\n"
    families_file(_families_file(tmp_path, body))
    assert set(load_fhir_profile_families()) == {"us_core", "xx_core"}
    data = load_profile_data("US")
    data["fhir_profiles"] = ["xx_core"]
    profile = CountryProfile.model_validate(data)
    assert profile.uses("xx_core") and not profile.uses("us_core")
    assert profile.profile_family("xx_core").registry is None


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("  xx_core:\n    source: not-in-the-manifest\n", "not in codes/sources.yaml"),
        ("  xx_core:\n    source: us-core\n    registry: no-such-table\n", "does not exist"),
        ("  XX-Core:\n    source: us-core\n", "lower case"),
    ],
)
def test_a_wrong_family_declaration_fails_at_load(tmp_path: Path, families_file, body: str, message: str) -> None:
    families_file(_families_file(tmp_path, body))
    with pytest.raises(ValueError, match=message):
        load_fhir_profile_families()


def test_an_unused_family_raises_for_the_country() -> None:
    with pytest.raises(KeyError):
        country_profile("US").profile_family("jp_core")
