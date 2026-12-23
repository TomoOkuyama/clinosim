"""Issue #4818: where every display text of the code registries comes from, and the attribution that follows.

``clinosim/codes/display_provenance.yaml`` claims an origin per registry file and language. The
tests check, offline, that every claim a bundled snapshot can answer holds (the text equals the
snapshot text), that every registry file and language is covered, that a source whose owner asks
for attribution is attributed for the texts clinosim ships from it, and that the counts written in
the third-party documents equal the files. A claim about a fetched package is checked when the
package is installed (the unit job has none, the release and nightly jobs do).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

import pytest
import yaml

from clinosim.codes.provenance import (
    AUTHORITATIVE_DIR,
    DATA_DIR,
    check_lang,
    load_provenance,
    origin_of,
    package_texts,
    provenance_table,
    registry_displays,
    snapshot_texts,
    source_ids_used,
)
from clinosim.codes.sources import load_sources, source
from clinosim.codes.terminology_cache import locate_package

pytestmark = pytest.mark.unit

_REPO = Path(__file__).resolve().parents[3]
_FILES = load_provenance().files
_CLAIMS = [
    (file, lang, claim)
    for file, entry in sorted(_FILES.items())
    for lang, claim in entry.langs().items()
    if claim.origin in ("snapshot", "package")
]


def _flat(text: str) -> str:
    """A text without any white space, so a wrapped line of NOTICE still equals the manifest text."""
    return "".join(text.split())


def test_every_registry_file_is_in_the_map_exactly_once() -> None:
    on_disk = {p.name for p in DATA_DIR.glob("*.yaml")}
    assert on_disk == set(_FILES), (
        f"not in the map: {sorted(on_disk - set(_FILES))}; in the map without a file: {sorted(set(_FILES) - on_disk)}"
    )


def test_map_names_only_known_sources() -> None:
    assert source_ids_used() <= {s.id for s in load_sources().sources}


@pytest.mark.parametrize("file", sorted(_FILES))
def test_every_language_of_a_file_has_a_claim(file: str) -> None:
    """A file with a ``codes`` table has one claim per language it holds text in, and no claim for another."""
    shown = registry_displays(file)
    entry = _FILES[file]
    if not shown:
        assert entry.other is not None, f"{file}: has no codes table, so the map uses `other`"
        return
    assert entry.other is None, f"{file}: has a codes table, so the map names its languages"
    held = {lang for texts in shown.values() for lang in texts}
    assert held <= {"en", "ja"}, f"{file}: text in a language the map cannot name: {sorted(held - {'en', 'ja'})}"
    assert held == set(entry.langs()), f"{file}: languages {sorted(held)} but the map names {sorted(entry.langs())}"


@pytest.mark.parametrize(("file", "lang", "claim"), [c for c in _CLAIMS if c[2].origin == "snapshot"])
def test_snapshot_claims_equal_the_snapshot(file: str, lang: str, claim) -> None:
    """Every display claimed from a snapshot equals the snapshot text; every exception really differs."""
    owned = {s.file for s in source(claim.source).snapshots}
    stray = sorted(set(claim.snapshots) - owned)
    assert not stray, f"{file} {lang}: {stray} not a snapshot of {claim.source}"
    reference: dict[str, frozenset[str]] = {}
    for name in claim.snapshots:
        for code, texts in snapshot_texts(name).items():
            reference[code] = reference.get(code, frozenset()) | texts
    problems = check_lang(file, lang, claim, reference)
    assert not problems, "\n".join(problems[:20])


@pytest.mark.parametrize(("file", "lang", "claim"), [c for c in _CLAIMS if c[2].origin == "package"])
def test_package_claims_equal_the_package(file: str, lang: str, claim) -> None:
    """The same check against the fetched package, when it is installed (JAMI texts must stay verbatim)."""
    pkgs = [p for s in load_sources().sources for p in s.packages if p.id == claim.package]
    assert pkgs, f"{file} {lang}: no package {claim.package!r} in the manifest"
    own = {p.id for p in source(claim.source).packages}
    assert claim.package in own, f"{file} {lang}: {claim.package} is not a package of {claim.source}"
    location = locate_package(pkgs[0])
    if location is None:
        pytest.skip(f"{claim.package} is not installed (clinosim terminology fetch --country jp --with-validation)")
    reference = package_texts(location.path, claim.codesystem)
    assert reference, f"{file} {lang}: the package holds no CodeSystem {claim.codesystem}"
    problems = check_lang(file, lang, claim, reference)
    assert not problems, "\n".join(problems[:20])


def test_authority_and_clinosim_claims_carry_no_snapshot_fields() -> None:
    for file, entry in _FILES.items():
        for claim in [entry.other, *entry.langs().values()]:
            if claim is not None and claim.origin in ("authority", "clinosim"):
                assert not claim.snapshots and not claim.package, file


def test_origin_of_answers_for_a_default_and_an_exception() -> None:
    default = origin_of("loinc.yaml", "10154-3", "en")
    assert default is not None and default["origin"] == "clinosim" and "release files" in str(default["detail"])
    exception = origin_of("rxnorm.yaml", "10582", "en")
    assert exception is not None and exception["origin"] == "clinosim" and "Curated" in str(exception["detail"])
    own = origin_of("k-codes.yaml", "E001", "ja")
    assert own is not None and own["origin"] == "clinosim" and "master" in str(own["detail"])
    assert origin_of("no-such-file.yaml", "x", "en") is None


def test_every_snapshot_held_by_a_claim_is_a_file_of_the_directory() -> None:
    names = {p.name for p in AUTHORITATIVE_DIR.glob("*.json")}
    used = {s for _f, _l, c in _CLAIMS for s in c.snapshots}
    assert used <= names


# --------------------------------------------------------------------------- attribution

_NOTICE = _flat((_REPO / "NOTICE").read_text(encoding="utf-8"))
_REQUIRES_ATTRIBUTION = re.compile(r"明記|attribut|acknowledg|following statement|BY-ND", re.I)


def _sources_with_text() -> set[str]:
    """Sources whose texts clinosim ships (a claim of the map, other than clinosim's own wording)."""
    return {sid for sid in source_ids_used()}


@pytest.mark.parametrize("sid", sorted(_sources_with_text()))
def test_a_source_that_asks_for_attribution_is_attributed_in_notice(sid: str) -> None:
    """The attribution text of a source whose displays clinosim ships stands in NOTICE, word for word."""
    src = source(sid)
    if src.attribution:
        assert _flat(src.attribution) in _NOTICE, f"{sid}: its attribution is not in NOTICE"


@pytest.mark.parametrize("sid", sorted(_sources_with_text()))
def test_a_license_statement_that_asks_for_attribution_has_an_attribution(sid: str) -> None:
    """A license fact that asks the user to state the source (明記, attribution, BY-ND) needs an attribution field."""
    src = source(sid)
    facts = " ".join([*(st.text for st in src.license.statements), src.license.handled_as or ""])
    if _REQUIRES_ATTRIBUTION.search(facts):
        assert src.attribution, f"{sid}: its license facts ask for attribution but the manifest holds none"


def test_notice_names_the_owner_of_every_source_with_shipped_text() -> None:
    """NOTICE or the inventory names the owner of each source that supplies displays (so none is shipped unnamed)."""
    notice = (_REPO / "NOTICE").read_text(encoding="utf-8")
    inventory = (_REPO / "THIRD_PARTY_TERMINOLOGIES.md").read_text(encoding="utf-8")
    body = _flat(notice + inventory)
    missing = []
    for sid in sorted(_sources_with_text()):
        src = source(sid)
        owner_parts = [p.strip() for p in re.split(r"[;/]", src.owner) if p.strip()]
        if not any(_flat(re.sub(r"\(.*?\)", "", part)) in body or _flat(part) in body for part in owner_parts):
            missing.append(f"{sid} ({src.owner})")
    assert not missing, f"NOTICE / THIRD_PARTY_TERMINOLOGIES.md do not name the owner of: {missing}"


# --------------------------------------------------------------------------- counts in the documents

_BEGIN = "<!-- BEGIN GENERATED: display-provenance-counts -->"
_END = "<!-- END GENERATED: display-provenance-counts -->"


@pytest.mark.parametrize(
    ("name", "lang"), [("THIRD_PARTY_TERMINOLOGIES.md", "en"), ("THIRD_PARTY_TERMINOLOGIES.ja.md", "ja")]
)
def test_the_generated_count_table_is_current(name: str, lang: Literal["en", "ja"]) -> None:
    """The table between the markers is exactly what the map and the files give (regenerate with
    ``clinosim terminology provenance`` and paste the table)."""
    body = (_REPO / name).read_text(encoding="utf-8")
    assert _BEGIN in body and _END in body, f"{name}: markers missing"
    block = body.split(_BEGIN, 1)[1].split(_END, 1)[0].strip().splitlines()
    assert block == provenance_table(lang), f"{name}: the generated table is stale"


def _count(path: Path) -> int:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data.get("concept"), list):
        return len(data["concept"])
    return len(data["codes"])


@pytest.mark.parametrize("name", ["THIRD_PARTY_TERMINOLOGIES.md", "THIRD_PARTY_TERMINOLOGIES.ja.md"])
def test_snapshot_entry_counts_in_the_document_equal_the_files(name: str) -> None:
    """Section 1 of the inventory gives the number of entries of each snapshot as the first number of the last cell."""
    rows = {}
    for line in (_REPO / name).read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        m = re.fullmatch(r"`([\w.\-]+\.json)`", cells[0]) if cells else None
        if m and len(cells) >= 6:
            number = re.match(r"[\d,]+", cells[-1])
            assert number, f"{name}: no number in the Entries cell of {m.group(1)}: {cells[-1]!r}"
            rows[m.group(1)] = int(number.group(0).replace(",", ""))
    on_disk = {p.name: _count(p) for p in AUTHORITATIVE_DIR.glob("*.json")}
    differ = sorted(set(on_disk) ^ set(rows))
    assert set(rows) == set(on_disk), f"{name}: snapshot rows {differ} differ from the directory"
    wrong = {f: (rows[f], on_disk[f]) for f in rows if rows[f] != on_disk[f]}
    assert not wrong, f"{name}: Entries (document, file): {wrong}"


def test_map_file_is_valid_yaml_with_a_metadata_block() -> None:
    raw = yaml.safe_load((_REPO / "clinosim" / "codes" / "display_provenance.yaml").read_text(encoding="utf-8"))
    assert raw["metadata"]["kind"] == "map"
