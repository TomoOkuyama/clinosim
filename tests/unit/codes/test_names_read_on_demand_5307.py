"""What needs no name of a code does not read the owner's files, some of which are large."""

from __future__ import annotations

import subprocess
import sys

import pytest

from clinosim.codes import loader

pytestmark = pytest.mark.unit


def _registry_systems() -> list[str]:
    return [key for key in loader.system_keys() if loader._load_registered_system(key) is not None]


def test_the_registry_and_the_full_system_agree() -> None:
    """The two views of a system differ in the names only."""
    for key in _registry_systems():
        if key in loader._load_fetched_bindings():
            continue
        registered, full = loader._load_registered_system(key), loader._load_system(key)
        assert registered is not None and full is not None
        assert list(registered.codes) == list(full.codes), key
        assert (registered.uri, registered.version, registered.siblings, registered.coding_display) == (
            full.uri,
            full.version,
            full.siblings,
            full.coding_display,
        ), key
        assert type(registered) is type(full), key


def test_a_uri_and_a_registration_check_read_no_names(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(codes: list[str]) -> dict[str, dict[str, str]]:
        raise AssertionError("the names were read")

    monkeypatch.setattr(loader, "_UPSTREAM_DISPLAYS", dict.fromkeys(loader._UPSTREAM_DISPLAYS, refuse))
    loader._load_system.cache_clear()
    try:
        assert loader.get_system_uri("yj") and loader.get_system_uri("loinc") == "http://loinc.org"
        assert loader.code_exists("icd-10", "I10")
        assert not loader.code_exists("icd-10", "I10X", exact=True)
        assert not loader.withholds_coding_display("loinc")
        with pytest.raises(AssertionError, match="names were read"):
            loader.display("loinc", "718-7")
    finally:
        loader._load_system.cache_clear()


def test_starting_the_command_reads_no_japanese_names() -> None:
    """A US run needs neither the price list nor the ICD-10 names of the ministry."""
    code = (
        "from clinosim.codes import icd10_text, mhlw_price_list\n"
        "def refuse(*a, **k): raise SystemExit('read at start-up')\n"
        "icd10_text.japanese_names = mhlw_price_list.japanese_names = refuse\n"
        "import clinosim.simulator.cli\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr[-2000:]
