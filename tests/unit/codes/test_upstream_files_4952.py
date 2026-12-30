"""Issues #4952 and #4950: upstream files are used as published, read once per process, and the SNOMED CT Global
Patient Set is the first of them.

Covers the bundled-file hash guard (no stray or modified file under ``clinosim/codes/upstream/``), the loader (hash
check on the first read, one parse per process, the guidance error for a fetch-required file that is not installed)
and the SNOMED CT display rule (GPS US preferred term, installed content first, a concept the GPS lacks or lists as
inactive carries its code only, no hierarchy use).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from clinosim.codes import fetched, loader, snomed_content, snomed_gps, sources, upstream
from clinosim.codes.loader import code_system
from clinosim.codes.sources import Source

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]
_GPS_ZIP = "SnomedINTL_GPSRelease_PRODUCTION_20260101T120000Z.zip"
_GPS_SHA = "f49909beb10ce0c9897863237730cfc5362d1a8a519d3f69e59121305facec75"


@pytest.fixture(autouse=True)
def _fresh_caches() -> object:
    """Each test starts and ends with empty upstream and SNOMED CT registry caches (every xdist worker has its own)."""
    upstream.clear_cache()
    loader._load_system.cache_clear()
    yield
    upstream.clear_cache()
    loader._load_system.cache_clear()


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------------------------------------------------------- bundled files


def test_the_gps_zip_is_bundled_byte_for_byte() -> None:
    """The package carries the GPS zip exactly as SNOMED International published it."""
    path = upstream.UPSTREAM_DIR / _GPS_ZIP
    assert _sha256(path) == _GPS_SHA
    assert upstream.manifest_entry("snomed-gps").sha256 == _GPS_SHA


def test_every_bundled_upstream_file_matches_its_manifest_hash_and_none_is_unlisted() -> None:
    """A file under clinosim/codes/upstream/ is listed in the manifest with its SHA-256, and every listed bundled file
    is there: no upstream file is modified, added or dropped without the manifest changing."""
    listed: dict[str, str] = {}
    for src in sources.load_sources().sources:
        if src.distribution == "bundled":
            listed |= {f.file: f.sha256 for f in src.upstream_files}
    on_disk = {
        p.name: _sha256(p) for p in upstream.UPSTREAM_DIR.iterdir() if p.is_file() and not p.name.startswith(".")
    }
    assert on_disk == listed


def test_the_zip_is_a_binary_in_git() -> None:
    """git must not rewrite the bytes of a bundled upstream file (line endings, filters)."""
    attributes = (_ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "clinosim/codes/upstream/" in attributes and "-text" in attributes


# ---------------------------------------------------------------- the loader


def _fake_source(tmp: Path, *, sha: str, distribution: str = "bundled", file: str = "t.tsv") -> Source:
    base = {
        "id": "fake-upstream",
        "name": "Fake",
        "owner": "nobody",
        "countries": ["us"],
        "handling": "bundled-upstream" if distribution == "bundled" else "user-imported",
        "distribution": distribution,
        "license": {"name": "test"},
        "upstream_files": [
            {
                "file": file,
                "sha256": sha,
                "url": "https://example.org/t.tsv",
                "retrieval_date": "2026-12-15",
                "format": "tsv",
                "key": "id",
            }
        ],
    }
    if distribution == "fetch-required":
        base |= {"optional": True, "licence_url": "https://example.org/licence"}
    return Source.model_validate(base)


def test_a_modified_file_is_refused_on_the_first_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The SHA-256 is checked before anything is parsed."""
    monkeypatch.setattr(upstream, "UPSTREAM_DIR", tmp_path)
    (tmp_path / "t.tsv").write_text("id\tname\n1\ta\n", encoding="utf-8")
    monkeypatch.setattr(sources, "source", lambda _id: _fake_source(tmp_path, sha="0" * 64))
    with pytest.raises(upstream.UpstreamFileError, match="does not match the SHA-256"):
        upstream.table("fake-upstream")
    assert upstream.parse_count() == 0


def test_a_plain_table_is_read_once_and_shared(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Two callers get the same parsed object; the counter shows one parse."""
    monkeypatch.setattr(upstream, "UPSTREAM_DIR", tmp_path)
    data = "id\tname\n1\ta\n2\tb\n"
    (tmp_path / "t.tsv").write_text(data, encoding="utf-8")
    monkeypatch.setattr(
        sources, "source", lambda _id: _fake_source(tmp_path, sha=hashlib.sha256(data.encode()).hexdigest())
    )
    first = upstream.table("fake-upstream")
    assert upstream.table("fake-upstream") is first
    assert upstream.row("fake-upstream", "2") == {"id": "2", "name": "b"}
    assert upstream.value("fake-upstream", "1", "name") == "a"
    assert upstream.value("fake-upstream", "9", "name") is None
    assert upstream.parse_count("fake-upstream") == 1
    upstream.clear_cache()
    assert upstream.parse_count() == 0


def test_a_missing_fetch_required_file_raises_the_guidance_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A fetch-required file that is not in the terminology cache raises the same error as any fetched source."""
    monkeypatch.setattr(
        sources, "source", lambda _id: _fake_source(tmp_path, sha="0" * 64, distribution="fetch-required")
    )
    with pytest.raises(fetched.FetchedContentMissingError):
        upstream.table("fake-upstream", cache=tmp_path / "cache")
    (tmp_path / "cache" / "fake-upstream#user").mkdir(parents=True)
    (tmp_path / "cache" / "fake-upstream#user" / "other.txt").write_text("x", encoding="utf-8")
    with pytest.raises(fetched.FetchedContentMissingError):
        upstream.table("fake-upstream", cache=tmp_path / "cache")


def test_a_fetch_required_file_is_read_from_the_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A fetched file is located in the terminology cache, verified and parsed the same way."""
    data = "id\tname\n7\tz\n"
    directory = tmp_path / "cache" / "fake-upstream#user"
    directory.mkdir(parents=True)
    (directory / "t.tsv").write_text(data, encoding="utf-8")
    sha = hashlib.sha256(data.encode()).hexdigest()
    monkeypatch.setattr(sources, "source", lambda _id: _fake_source(tmp_path, sha=sha, distribution="fetch-required"))
    assert upstream.value("fake-upstream", "7", "name", cache=tmp_path / "cache") == "z"


def test_the_manifest_rejects_a_bad_upstream_entry() -> None:
    """A table needs its key column, an archive its members, and a hash is 64 hex digits."""
    with pytest.raises(ValueError, match="key column"):
        sources.UpstreamFile.model_validate(
            {"file": "a.tsv", "sha256": "0" * 64, "url": "u", "retrieval_date": "2026-12-15", "format": "tsv"}
        )
    with pytest.raises(ValueError, match="members"):
        sources.UpstreamFile.model_validate(
            {"file": "a.zip", "sha256": "0" * 64, "url": "u", "retrieval_date": "2026-12-15", "format": "zip-member"}
        )
    with pytest.raises(ValueError, match="64 lowercase"):
        sources.UpstreamFile.model_validate(
            {"file": "a.tsv", "sha256": "xyz", "url": "u", "retrieval_date": "2026-12-15", "format": "tsv", "key": "id"}
        )


# ---------------------------------------------------------------- SNOMED CT displays


def test_the_gps_is_parsed_once_per_process() -> None:
    """The zip is read on the first display lookup; further lookups, systems and notices reuse the cached rows."""
    assert upstream.parse_count() == 0
    snomed_gps.gps_displays()
    snomed_gps.displays()
    snomed_gps.displays()
    assert upstream.parse_count("snomed-gps") == 1


def test_a_display_is_the_gps_us_preferred_term(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """With no installed content the US display is the GPS preferred term (not a synonym clinosim once chose)."""
    monkeypatch.setenv("CLINOSIM_TERMINOLOGY_DIR", str(tmp_path / "empty"))
    system = code_system("snomed-ct")
    assert system is not None
    assert system.display("45007003", "en") == "Low blood pressure"
    assert system.display("64033007", "en") == "Kidney structure"


def test_a_concept_the_gps_lacks_or_lists_inactive_has_no_display(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The three US Edition extension concepts, the legacy concept the GPS omits, and the concepts the GPS marks
    inactive are written with their code only (no retired term is shown as current)."""
    monkeypatch.setenv("CLINOSIM_TERMINOLOGY_DIR", str(tmp_path / "empty"))
    system = code_system("snomed-ct")
    assert system is not None
    absent = ("454381000124105", "454401000124105", "454411000124108", "303408005")
    inactive = ("103693007", "227037002", "256349002")
    for code in absent + inactive:
        assert system.code_exists(code, exact=True), code
        assert system.display(code, "en") is None, code
    assert set(snomed_gps.gps_displays()) == set(snomed_content.load_used_ids()) - set(absent) - set(inactive)


def test_installed_content_takes_precedence_over_the_gps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The user's own SNOMED CT content overrides the GPS term and supplies a concept the GPS lacks."""
    monkeypatch.setenv("CLINOSIM_TERMINOLOGY_DIR", str(tmp_path / "cache"))
    snomed_content.install(
        "US 20260301", "rf2", {"45007003": {"en": "TEST TERM own"}, "454381000124105": {"en": "TEST TERM extension"}}
    )
    loader._load_system.cache_clear()
    system = code_system("snomed-ct")
    assert system is not None
    assert system.display("45007003", "en") == "TEST TERM own"
    assert system.display("454381000124105", "en") == "TEST TERM extension"
    assert system.display("64033007", "en") == "Kidney structure"  # still the GPS term


def test_clinosim_uses_no_snomed_ct_hierarchy_or_relationship() -> None:
    """Only the GPS columns (identifier, active, FSN, US preferred term) and the RF2 description and language files
    are read: no relationship file, no IS-A (116680003), no concept-definition use."""
    needles = ("sct2_Relationship", "116680003", "Relationship_Snapshot", "$subsumes", "ValueSet/$expand?filter")
    offenders: list[str] = []
    for path in (_ROOT / "clinosim").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        offenders += [f"{path.relative_to(_ROOT)}: {n}" for n in needles if n in text]
    assert not offenders, offenders
