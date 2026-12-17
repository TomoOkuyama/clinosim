"""Issue #4933: every source of the manifest has a NOTICE entry, and every generated output
directory carries the third-party notice file.

The notices are written once in ``clinosim/codes/third_party_notices.yaml``; ``NOTICE`` carries the
same text and the output file is made from it.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from clinosim.codes.notices import (
    NOTICE_FILENAME,
    entries_for_country,
    load_notices,
    render_block,
    render_output_notice,
    write_output_notice,
)
from clinosim.codes.sources import load_sources

pytestmark = pytest.mark.unit

_REPO = Path(__file__).resolve().parents[3]
_NOTICE = (_REPO / "NOTICE").read_text(encoding="utf-8")


def _headings(text: str) -> set[str]:
    """The heading lines of NOTICE: a line followed by a line made only of dashes."""
    lines = text.split("\n")
    return {lines[i - 1] for i in range(1, len(lines)) if lines[i] and set(lines[i]) == {"-"} and lines[i - 1].strip()}


def _covering() -> dict[str, str]:
    """Source id -> the NOTICE heading that covers it."""
    notices = load_notices()
    cover: dict[str, str] = {}
    for entry in notices["entries"]:
        for sid in entry.get("source_ids") or []:
            cover[sid] = entry["heading"]
    for item in notices["covered_elsewhere"]:
        for sid in item["source_ids"]:
            cover[sid] = item["heading"]
    return cover


def test_every_source_has_a_notice_entry() -> None:
    """Each id of sources.yaml is covered by an entry whose heading is a heading of NOTICE."""
    cover = _covering()
    headings = _headings(_NOTICE)
    ids = [s.id for s in load_sources().sources]
    missing = [sid for sid in ids if sid not in cover]
    assert not missing, f"sources without a NOTICE entry (add one to third_party_notices.yaml): {missing}"
    no_heading = {sid: cover[sid] for sid in ids if cover[sid] not in headings}
    assert not no_heading, f"NOTICE has no heading for: {no_heading}"


def test_notice_entries_name_only_known_sources() -> None:
    """An id in the notice data that is not in sources.yaml is a typo or a removed source."""
    known = {s.id for s in load_sources().sources}
    assert set(_covering()) <= known


def test_notice_carries_each_entry_word_for_word() -> None:
    """The text in third_party_notices.yaml and in NOTICE is the same; the first differing entry is named."""
    for entry in load_notices()["entries"]:
        block = render_block(entry)
        assert block in _NOTICE, f"NOTICE does not carry the entry '{entry['heading']}' word for word"


def test_entry_headings_are_unique() -> None:
    """Two entries with one heading would be one block in NOTICE."""
    heads = [e["heading"] for e in load_notices()["entries"]]
    assert len(heads) == len(set(heads))


def test_every_entry_says_what_was_read_and_when() -> None:
    """Each entry names a page or says that none was read, and the date it was read."""
    for entry in load_notices()["entries"]:
        text = entry["text"]
        assert re.search(r"2026-12-\d\d", text), entry["heading"]
        assert "Owner" in text, entry["heading"]


def test_us_and_jp_outputs_list_their_own_sources() -> None:
    """A US output names the CDC and RxNorm entries and no Japanese government entry; JP is the reverse."""
    us = {e["id"] for e in entries_for_country("US")}
    jp = {e["id"] for e in entries_for_country("JP")}
    assert {"rxnorm", "cvx", "cdc-nchs-material", "ucum"} <= us
    assert "gov-standard-terms" not in us
    assert {"gov-standard-terms", "japan-post", "ucum"} <= jp
    assert "rxnorm" not in jp


def test_output_notice_file_is_written(tmp_path: Path) -> None:
    """write_output_notice puts THIRD_PARTY_NOTICES.txt at the output root with the entries' text."""
    path = write_output_notice(tmp_path / "out", "US")
    assert path == tmp_path / "out" / NOTICE_FILENAME
    text = path.read_text(encoding="utf-8")
    assert text == render_output_notice("US")
    assert "This product uses publicly available data from the U.S. National Library of Medicine (NLM)," in text
    assert "Version 1.2, December 2026" in text


def test_jp_output_notice_carries_the_processing_statement(tmp_path: Path) -> None:
    """The JP file carries the 出典 line and the statement that clinosim processed the content."""
    text = write_output_notice(tmp_path, "JP").read_text(encoding="utf-8")
    assert "clinosim が加工して作成" in text
    assert "clinosim contributors" in text


def test_run_exports_writes_the_notice_even_for_cif_only(tmp_path: Path) -> None:
    """Every CLI run goes through _run_exports; a CIF-only run still gets the notice at the output root."""
    from clinosim.simulator.cli_common import _run_exports

    cif = tmp_path / "cif"
    cif.mkdir()
    _run_exports(["cif"], str(cif), str(tmp_path), "JP")
    assert (tmp_path / NOTICE_FILENAME).read_text(encoding="utf-8") == render_output_notice("JP")


def test_output_notice_names_the_sources_once_written_only_in_notice() -> None:
    """CPT, DICOM, the WHO and MHLW ICD-10 text, MEDIS-DC and the 医科診療行為マスター travel with the output of the
    countries whose data carries them, not only in the repository NOTICE."""
    us = {e["id"] for e in entries_for_country("US")}
    jp = {e["id"] for e in entries_for_country("JP")}
    assert {"cpt", "dicom"} <= us
    assert {"dicom", "icd10-who", "icd10-mhlw-ja", "medis", "ssk-medical-procedures"} <= jp
    assert "cpt" not in jp
    assert not {"medis", "ssk-medical-procedures", "icd10-mhlw-ja"} & us
