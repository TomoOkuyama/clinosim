"""Pending specification-row fragments and their consolidation (Issue #4357).

The fragments in ``docs/design-guides/pending-rows/`` are checked here
(format, target, both languages, one physical line per paragraph, file name),
and ``scripts/consolidate_spec_rows.py`` is exercised on temporary copies.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.unit.docs.spec_documents import ROOT, consolidate_spec_rows, read_document

pytestmark = pytest.mark.unit

csr = consolidate_spec_rows

_DOC_EN = """# Spec

## 1. Rules

| Rule | Guard |
|---|---|
| First rule. | `a` |

Text after the table.

## 2. Other

| A | B | C |
|---|---|---|
| 1 | 2 | 3 |

Middle.

| D | E |
|---|---|
| 4 | 5 |

## Dependencies

- `clinosim.modules.order` — orders.
"""
_DOC_JA = (
    _DOC_EN.replace("## 1. Rules", "## 1. 規則")
    .replace("## 2. Other", "## 2. その他")
    .replace("## Dependencies", "## 依存")
)


def _fragment(body_en: str, body_ja: str, *, section: str = "## 1. Rules", section_ja: str = "## 1. 規則",
              kind: str = "row", extra: str = "", target: str = "docs/spec.md") -> str:  # fmt: skip
    return (
        f"---\ntarget: {target}\nsection: {section!r}\nsection_ja: {section_ja!r}\nkind: {kind}\n{extra}---\n\n"
        f"## en\n\n{body_en}\n\n## ja\n\n{body_ja}\n"
    )


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/spec.md").write_text(_DOC_EN, encoding="utf-8")
    (tmp_path / "docs/spec.ja.md").write_text(_DOC_JA, encoding="utf-8")
    pending = tmp_path / csr.PENDING_DIR
    pending.mkdir(parents=True)
    (pending / "README.md").write_text("# How to\n", encoding="utf-8")
    (pending / "README.ja.md").write_text("# 手順\n", encoding="utf-8")
    return tmp_path


def _write(repo: Path, name: str, text: str) -> Path:
    path = repo / csr.PENDING_DIR / name
    path.write_text(text, encoding="utf-8")
    return path


# --- the fragments of this repository --------------------------------------------------------------------------


def test_pending_directory_has_its_readme_pair() -> None:
    pending = ROOT / csr.PENDING_DIR
    assert (pending / "README.md").is_file() and (pending / "README.ja.md").is_file()


def test_every_fragment_is_well_formed_and_fits_its_target() -> None:
    """Format, target and its Japanese counterpart exist, both languages, and the text fits the section."""
    for fragment in csr.load_fragments(ROOT):
        for lang in csr.LANGS:
            path = ROOT / fragment.target_for(lang)
            assert path.is_file(), f"{fragment.path.name}: {fragment.target_for(lang)} does not exist"
            assert fragment.text[lang] in read_document(path)


def test_fragment_file_names_are_unique() -> None:
    names = [p.name for p in csr.fragment_files(ROOT)]
    assert all(csr.FRAGMENT_NAME.match(n) for n in names), names
    assert len({n.lower() for n in names}) == len(names)


# --- the format checks -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "text", "message"),
    [
        ("Bad_Name.md", _fragment("| R. | `b` |", "| 規則。 | `b` |"), "file name"),
        ("1-a.md", "## en\n\n| a | b |\n", "front matter"),
        ("1-a.md", _fragment("| R. | `b` |", "| 規則。 | `b` |", kind="cell"), "'kind'"),
        ("1-a.md", _fragment("| R. | `b` |", "| 規則。 | `b` |", extra="owner: me\n"), "front matter keys"),
        ("1-a.md", _fragment("| R. | `b` |", "| 規則。 | `b` |", target="docs/spec.ja.md"), "English document"),
        ("1-a.md", _fragment("| R. | `b` |", "| 規則。 | `b` |", section="Rules"), "full heading line"),
        (
            "1-a.md",
            "---\ntarget: docs/spec.md\nsection: '## 1. Rules'\nsection_ja: '## 1. 規則'\nkind: row\n---\n\n"
            "## en\n\n| R. | `b` |\n",
            "'## en' followed by '## ja'",
        ),  # fmt: skip
        ("1-a.md", _fragment("| R. | `b` |", ""), "empty"),
        ("1-a.md", _fragment("| R. |\n| S. |", "| 規則。 | `b` |"), "exactly one line"),
        ("1-a.md", _fragment("- item", "- 項目", kind="item", extra="table: 2\n"), "'table'"),
        ("1-a.md", _fragment("A wrapped\nparagraph.", "段落。", kind="paragraph"), "one physical line"),
    ],
)
def test_malformed_fragment_is_rejected(repo: Path, name: str, text: str, message: str) -> None:
    with pytest.raises(csr.FragmentError, match=message):
        csr.parse_fragment(_write(repo, name, text))


def test_two_paragraphs_separated_by_a_blank_line_are_accepted(repo: Path) -> None:
    fragment = csr.parse_fragment(_write(repo, "1-a.md", _fragment("One.\n\nTwo.", "一。\n\n二。", kind="paragraph")))
    assert fragment.text == {"en": "One.\n\nTwo.", "ja": "一。\n\n二。"}


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (_fragment("| R. | `b` | c |", "| 規則。 | `b` | c |"), "3 cells, the table has 2"),
        (_fragment("| R. |", "| 規則。 |", section="## 9. None"), "occurs 0 times"),
        (_fragment("| 1 | 2 |", "| 1 | 2 |", section="## 2. Other", section_ja="## 2. その他"), "name one with"),
        (
            _fragment("| 1 | 2 |", "| 1 | 2 |", section="## 2. Other", section_ja="## 2. その他", extra="table: 3\n"),
            "not 3",
        ),  # fmt: skip
    ],
)
def test_fragment_that_does_not_fit_its_target_is_rejected(repo: Path, text: str, message: str) -> None:
    _write(repo, "1-a.md", text)
    with pytest.raises(csr.FragmentError, match=message):
        csr.read_document(repo / "docs/spec.md", repo)


# --- the reader --------------------------------------------------------------------------------------------------


def test_reader_appends_a_row_to_the_end_of_its_table_in_each_language(repo: Path) -> None:
    _write(repo, "4357-new-rule.md", _fragment("| New rule. | `n` |", "| 新しい規則。 | `n` |"))
    en = csr.read_document(repo / "docs/spec.md", repo)
    ja = csr.read_document(repo / "docs/spec.ja.md", repo)
    assert "| First rule. | `a` |\n| New rule. | `n` |\n\nText after the table." in en
    assert "| First rule. | `a` |\n| 新しい規則。 | `n` |\n\nText after the table." in ja
    assert "新しい規則" not in en and "New rule" not in ja


def test_reader_picks_the_named_table_and_counts_escaped_pipes(repo: Path) -> None:
    extra = "table: 2\n"
    row = "| `a \\| b` | x |"
    _write(repo, "1-a.md", _fragment(row, row, section="## 2. Other", section_ja="## 2. その他", extra=extra))
    en = csr.read_document(repo / "docs/spec.md", repo)
    assert "| 4 | 5 |\n| `a \\| b` | x |\n" in en


def test_reader_appends_items_and_paragraphs_at_the_end_of_the_section(repo: Path) -> None:
    _write(
        repo,
        "2-dep.md",
        _fragment(
            "- `clinosim.modules.drug_safety` — gate.",
            "- `clinosim.modules.drug_safety` — ゲート。",
            kind="item",
            section="## Dependencies",
            section_ja="## 依存",
        ),  # fmt: skip
    )
    _write(repo, "3-para.md", _fragment("A note.", "注記。", kind="paragraph"))
    en = csr.read_document(repo / "docs/spec.md", repo)
    assert en.endswith("- `clinosim.modules.order` — orders.\n- `clinosim.modules.drug_safety` — gate.\n")
    assert "Text after the table.\n\nA note.\n\n## 2. Other" in en
    ja = csr.read_document(repo / "docs/spec.ja.md", repo)
    assert "Text after the table.\n\n注記。\n\n## 2. その他" in ja


def test_reader_returns_the_document_unchanged_without_fragments(repo: Path) -> None:
    assert csr.read_document(repo / "docs/spec.md", repo) == _DOC_EN


# --- the consolidation -------------------------------------------------------------------------------------------


def test_consolidation_appends_in_file_name_order_and_deletes_the_fragments(repo: Path) -> None:
    second = _write(repo, "4400-b.md", _fragment("| B. | `b` |", "| B。 | `b` |"))
    first = _write(repo, "4357-a.md", _fragment("| A. | `a` |", "| A。 | `a` |"))
    expected = {
        lang: csr.read_document(repo / p, repo) for lang, p in (("en", "docs/spec.md"), ("ja", "docs/spec.ja.md"))
    }
    actions = csr.consolidate(repo)
    assert (repo / "docs/spec.md").read_text(encoding="utf-8") == expected["en"]
    assert (repo / "docs/spec.ja.md").read_text(encoding="utf-8") == expected["ja"]
    assert "| First rule. | `a` |\n| A. | `a` |\n| B. | `b` |\n" in expected["en"]
    assert "| First rule. | `a` |\n| A。 | `a` |\n| B。 | `b` |\n" in expected["ja"]
    assert not first.exists() and not second.exists()
    assert (repo / csr.PENDING_DIR / "README.md").exists()
    assert actions[-2:] == [
        f"delete {csr.PENDING_DIR.as_posix()}/4357-a.md",
        f"delete {csr.PENDING_DIR.as_posix()}/4400-b.md",
    ]
    assert csr.consolidate(repo) == []  # nothing left to do


def test_check_mode_changes_nothing(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    fragment = _write(repo, "4357-a.md", _fragment("| A. | `a` |", "| A。 | `a` |"))
    assert csr.main(["--check", "--root", str(repo)]) == 0
    out = capsys.readouterr().out
    assert "would append 4357-a.md (row) to docs/spec.md under ## 1. Rules" in out
    assert "would append 4357-a.md (row) to docs/spec.ja.md under ## 1. 規則" in out
    assert "would delete docs/design-guides/pending-rows/4357-a.md" in out
    assert fragment.exists()
    assert (repo / "docs/spec.md").read_text(encoding="utf-8") == _DOC_EN


def test_a_fragment_whose_japanese_target_is_missing_is_rejected(repo: Path) -> None:
    (repo / "docs/spec.ja.md").unlink()
    _write(repo, "1-a.md", _fragment("| A. | `a` |", "| A。 | `a` |"))
    with pytest.raises(csr.FragmentError, match="docs/spec.ja.md does not exist"):
        csr.consolidate(repo, check=True)


def test_a_fragment_that_does_not_fit_leaves_every_file_unchanged(repo: Path) -> None:
    good = _write(repo, "1-good.md", _fragment("| A. | `a` |", "| A。 | `a` |"))
    _write(repo, "2-bad.md", _fragment("| A. |", "| A。 |", section="## 9. None"))
    assert csr.main(["--root", str(repo)]) == 1
    assert good.exists()
    assert (repo / "docs/spec.md").read_text(encoding="utf-8") == _DOC_EN
