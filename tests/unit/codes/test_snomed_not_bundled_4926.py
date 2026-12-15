"""Issue #4926: clinosim ships no SNOMED CT description; US displays come from the user's own SNOMED CT content.

The guard keeps every removed file and every description out of the tree (the wheel and the sdist pack all of
``clinosim/``). The descriptions are not written here: ``snomed_removed_hashes.txt`` holds only SHA-256 digests of
``<concept id>|<normalised description>`` for the multi-word English descriptions that were bundled before the
removal (single words are ordinary vocabulary, not a description). A comment that sits on a line with a concept
identifier must not equal one of them. Names that clinosim itself writes for its own concepts (a department name, a
table key) are not descriptions and are not in scope.

Also covers the test-only switch, the RF2 reader (on a synthetic fixture whose terms are placeholders, not SNOMED
text), the identifier registry and the notice file.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tokenize
from pathlib import Path

import pytest

from clinosim.codes import fetched, loader, snomed_content
from clinosim.codes.loader import code_system
from clinosim.codes.notices import render_output_notice
from clinosim.datafiles import load_data_yaml

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]
_CLINOSIM = _ROOT / "clinosim"
_HASHES = frozenset((Path(__file__).parent / "snomed_removed_hashes.txt").read_text().split())
_ID = re.compile(r"(?<![\d.])(\d{6,18})(?!\d)")


@pytest.fixture(autouse=True)
def _fresh_snomed_registry() -> object:
    """The loader caches the SNOMED CT system with the display texts of the moment; start and end each test clean."""
    loader._load_system.cache_clear()
    yield
    loader._load_system.cache_clear()


_REMOVED = ("authoritative/snomed_ct_tx.json", "authoritative/snomed_allergy_tx.json")


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def _comment(path: str, lines: list[str], index: int, py_comments: dict[int, int]) -> str:
    line = lines[index]
    if path.endswith(".md"):
        return line
    if path.endswith(".py"):
        col = py_comments.get(index + 1)
        return line[col:] if col is not None else ""
    match = re.search(r"(^|\s)#(\s|$|[^\w{])", line)
    return line[match.start() :] if match else ""


def _described(comment: str, code: str) -> str | None:
    words = _words(comment)
    for start in range(len(words)):
        for stop in range(start + 2, min(len(words), start + 12) + 1):
            digest = hashlib.sha256(f"{code}|{' '.join(words[start:stop])}".encode()).hexdigest()
            if digest in _HASHES:
                return " ".join(words[start:stop])
    return None


def _tracked(suffixes: tuple[str, ...]) -> list[Path]:
    out = subprocess.run(
        ["git", "-C", str(_ROOT), "ls-files", "clinosim"], capture_output=True, text=True, check=True
    ).stdout.split()
    return [_ROOT / f for f in out if f.endswith(suffixes)]


def test_the_removed_snapshots_are_not_in_the_package() -> None:
    """The two SNOMED CT snapshot files are gone, and no file of clinosim/ is named like one."""
    for rel in _REMOVED:
        assert not (_CLINOSIM / "codes" / rel).exists(), rel
    names = [p.name for p in _CLINOSIM.rglob("*") if p.is_file() and "snomed" in p.name.lower() and "tx" in p.name]
    assert not [n for n in names if n.endswith(".json")], names


def test_the_registry_holds_identifiers_only() -> None:
    """snomed-ct.yaml lists identifiers with empty entries: no name, synonym or translation of any kind."""
    data = load_data_yaml(_CLINOSIM / "codes" / "data" / "snomed-ct.yaml")
    assert data["codes"], "the registry lists the identifiers clinosim uses"
    assert all(not v for v in data["codes"].values()), "an identifier entry carries text"
    assert all(str(k).isdigit() for k in data["codes"])


def test_no_description_stands_next_to_an_identifier_in_a_comment() -> None:
    """A comment on a line with a SNOMED CT concept identifier does not quote one of the removed descriptions."""
    found: list[str] = []
    for path in _tracked((".yaml", ".yml", ".py", ".md")):
        rel = path.relative_to(_ROOT).as_posix()
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        py_comments: dict[int, int] = {}
        if rel.endswith(".py"):
            try:
                py_comments = {
                    t.start[0]: t.start[1]
                    for t in tokenize.generate_tokens(io.StringIO(text).readline)
                    if t.type == tokenize.COMMENT
                }
            except tokenize.TokenError:
                continue
        for i, line in enumerate(lines):
            codes = _ID.findall(line)
            if not codes:
                continue
            comment = _comment(rel, lines, i, py_comments)
            hit = next((h for c in codes if comment and (h := _described(comment, c))), None)
            if hit:
                found.append(f"{rel}:{i + 1}")
    assert not found, "SNOMED CT description next to an identifier (remove it):\n" + "\n".join(found[:20])


def test_every_identifier_a_mapping_table_uses_is_in_the_registry() -> None:
    """The fetch asks for the registry's identifiers; an identifier used by a mapping table but missing here would
    have no display for the user."""
    registry = {str(k) for k in load_data_yaml(_CLINOSIM / "codes" / "data" / "snomed-ct.yaml")["codes"]}
    from clinosim.codes.snomed import snomed_map, snomed_phrase_codes

    used: set[str] = set(snomed_phrase_codes())
    maps = load_data_yaml(_CLINOSIM / "codes" / "data" / "snomed-maps.yaml")
    for kind in maps:
        if kind == "metadata":
            continue
        used |= {code for code in snomed_map(kind).values() if code.isdigit()}
    missing = sorted(used - registry)
    assert not missing, (
        f"identifiers of snomed-maps.yaml / procedure-phrase-to-snomed.yaml not in snomed-ct.yaml: {missing}"
    )


# ---------------------------------------------------------------- test-only switch


def test_codes_only_switch_is_refused_outside_pytest_and_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    """The switch works under pytest; a plain process (no pytest, no CI) refuses it."""
    monkeypatch.setenv(fetched.TEST_CODES_ONLY_ENV, "1")
    assert fetched.snomed_codes_only() is True
    env = {k: v for k, v in os.environ.items() if k not in ("PYTEST_CURRENT_TEST", "CI")}
    env[fetched.TEST_CODES_ONLY_ENV] = "1"
    done = subprocess.run(
        [sys.executable, "-c", "from clinosim.codes import fetched; fetched.snomed_codes_only()"],
        capture_output=True,
        text=True,
        env=env,
        cwd=_ROOT,
        check=False,
    )
    assert done.returncode != 0 and "tests and CI only" in done.stderr


def test_the_switch_leaves_codes_without_display(monkeypatch: pytest.MonkeyPatch) -> None:
    """With the switch on a registered concept resolves to an entry with no text, so a coding carries only its code."""
    monkeypatch.setenv(fetched.TEST_CODES_ONLY_ENV, "1")
    loader._load_system.cache_clear()
    system = code_system("snomed-ct")
    assert system is not None and system.code_exists("387713003", exact=True)
    assert system.display("387713003", "en") is None
    loader._load_system.cache_clear()


# ---------------------------------------------------------------- RF2 reader (synthetic fixture)

_DESC_HEAD = "id\teffectiveTime\tactive\tmoduleId\tconceptId\tlanguageCode\ttypeId\tterm\tcaseSignificanceId"
_LANG_HEAD = "id\teffectiveTime\tactive\tmoduleId\trefsetId\treferencedComponentId\tacceptabilityId"


def _write_release(root: Path, *, us_preferred: bool = True) -> Path:
    """A tiny RF2 release with made-up terms (``TEST TERM <id>``): not SNOMED CT text."""
    root.mkdir(parents=True)
    rows = [
        (
            "1001",
            "20250201",
            "1",
            "900",
            "387713003",
            "en",
            "900000000000013009",
            "TEST TERM 387713003 (preferred)",
            "0",
        ),
        ("1002", "20250201", "1", "900", "387713003", "en", "900000000000013009", "TEST TERM 387713003 (other)", "0"),
        ("1003", "20250201", "1", "900", "387713003", "en", "900000000000003001", "TEST TERM 387713003 (fsn)", "0"),
        (
            "1004",
            "20250201",
            "0",
            "900",
            "387713003",
            "en",
            "900000000000013009",
            "TEST TERM 387713003 (inactive)",
            "0",
        ),
        ("1005", "20250201", "1", "900", "277132007", "en", "900000000000013009", "TEST TERM 277132007 (gb only)", "0"),
        (
            "1006",
            "20250201",
            "1",
            "900",
            "999999999",
            "en",
            "900000000000013009",
            "TEST TERM outside the registry",
            "0",
        ),
    ]
    (root / "sct2_Description_Snapshot-en_INT_20250201.txt").write_text(
        "\n".join([_DESC_HEAD, *("\t".join(r) for r in rows)]) + "\n", encoding="utf-8"
    )
    pref, acc = "900000000000548007", "900000000000549004"
    us, gb = "900000000000509007", "900000000000508004"
    lang = [
        ("a1", "20250201", "1", "900", us if us_preferred else gb, "1001", pref),
        ("a2", "20250201", "1", "900", us, "1002", acc),
        ("a3", "20250201", "0", "900", us, "1004", pref),
        ("a4", "20250201", "1", "900", gb, "1005", pref),
    ]
    (root / "der2_cRefset_LanguageSnapshot-en_INT_20250201.txt").write_text(
        "\n".join([_LANG_HEAD, *("\t".join(r) for r in lang)]) + "\n", encoding="utf-8"
    )
    return root


def test_the_rf2_reader_takes_the_us_preferred_active_synonym(tmp_path: Path) -> None:
    """The preferred US English synonym wins over another synonym and over an inactive one; the FSN is kept; the
    British English preferred term stands in only when the US refset has none; concepts outside the list are skipped."""
    release = _write_release(tmp_path / "rel")
    edition, found = snomed_content.read_rf2(release, ["387713003", "277132007", "1"])
    assert edition == "INT 20250201"
    assert found["387713003"] == {"en": "TEST TERM 387713003 (preferred)", "fsn": "TEST TERM 387713003 (fsn)"}
    assert found["277132007"]["en"] == "TEST TERM 277132007 (gb only)"
    assert "999999999" not in found


def test_the_rf2_reader_reads_a_zip(tmp_path: Path) -> None:
    """A zip of the release works like the directory."""
    import zipfile

    release = _write_release(tmp_path / "rel")
    archive = tmp_path / "release.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        for item in release.iterdir():
            zf.write(item, f"Snapshot/Terminology/{item.name}")
    assert snomed_content.read_rf2(archive, ["387713003"])[1]["387713003"]["en"] == "TEST TERM 387713003 (preferred)"


def test_the_rf2_reader_names_a_missing_file(tmp_path: Path) -> None:
    """A directory with no Description snapshot is refused with the file name pattern."""
    (tmp_path / "empty").mkdir()
    with pytest.raises(snomed_content.SnomedContentError, match="Description snapshot"):
        snomed_content.read_rf2(tmp_path / "empty")


def test_install_then_the_display_is_read_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """install() writes the edition and the preferred terms of the registry's concepts; the resolver and the output
    notice read them; the codes-only switch hides them."""
    monkeypatch.setenv("CLINOSIM_TERMINOLOGY_DIR", str(tmp_path / "cache"))
    monkeypatch.delenv(fetched.TEST_CODES_ONLY_ENV, raising=False)
    release = _write_release(tmp_path / "rel")
    edition, found = snomed_content.read_rf2(release)
    path, absent = snomed_content.install(edition, "rf2", found)
    payload = json.loads((path / fetched.SNOMED_FILE).read_text(encoding="utf-8"))
    assert payload["edition"] == "INT 20250201" and payload["origin"] == "rf2"
    assert set(payload["concepts"]) == {"387713003", "277132007"}
    assert "387713003" not in absent and len(absent) == len(snomed_content.used_ids()) - 2
    loader._load_system.cache_clear()
    assert fetched.snomed_displays()["387713003"] == {"en": "TEST TERM 387713003 (preferred)"}
    assert code_system("snomed-ct").display("387713003") == "TEST TERM 387713003 (preferred)"  # type: ignore[union-attr]
    assert fetched.snomed_edition() == "INT 20250201"
    assert "SNOMED CT edition of the display texts in this output: INT 20250201" in render_output_notice("US")
    monkeypatch.setenv(fetched.TEST_CODES_ONLY_ENV, "1")
    assert fetched.snomed_displays() == {} and fetched.snomed_edition() is None
    assert "none (the SNOMED CT codings carry codes" in render_output_notice("US")
    loader._load_system.cache_clear()


def test_install_refuses_an_empty_result(tmp_path: Path) -> None:
    """Nothing is installed when none of the registry's concepts was found."""
    with pytest.raises(snomed_content.SnomedContentError, match="nothing was installed"):
        snomed_content.install("x", "rf2", {}, cache=tmp_path)


def test_a_tx_server_must_be_named_with_https() -> None:
    """There is no default server and a plain http address is refused (except localhost)."""
    with pytest.raises(snomed_content.SnomedContentError, match="https"):
        snomed_content.lookup_tx_server("http://example.org/fhir", ["387713003"])


def test_us_generation_stops_without_content_and_japan_does_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The preflight lists SNOMED CT for the US with the bilingual fetch guidance; Japan needs none of it."""
    monkeypatch.delenv(fetched.TEST_CODES_ONLY_ENV, raising=False)
    missing = fetched.missing_sources("us", cache=tmp_path)
    assert [m.source.id for m in missing] == ["snomed-ct"]
    text = fetched.render_missing(missing, "us", cache=tmp_path)
    assert "clinosim terminology fetch snomed-ct --snomed-rf2 PATH --accept-license snomed-ct" in text
    assert "https://www.snomed.org/get-snomed" in text
    assert all(m.source.id != "snomed-ct" for m in fetched.missing_sources("jp", cache=tmp_path))
    monkeypatch.setenv(fetched.TEST_CODES_ONLY_ENV, "1")
    assert fetched.missing_sources("us", cache=tmp_path) == []
