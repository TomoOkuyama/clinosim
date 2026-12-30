"""Issue #4927: the JAMI packages (JP Core, JP-CLINS, JP-eCheckup, jpfhir-terminology) and JLAC10 are read from the
fetched packages; no file of their text is in the tree or the package.

Spec: ``docs/design-guides/fetched-terminology-spec.md``, section 8.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from clinosim.codes import fetched
from clinosim.codes.loader import _load_fetched_bindings, system_keys
from clinosim.codes.sources import load_sources

pytestmark = pytest.mark.unit

_CLINOSIM = Path(__file__).resolve().parents[3] / "clinosim"

_REMOVED_NAMES = frozenset(
    {
        "jlac10.yaml",
        "jlac10_jslm_137.json",
        "jfagy_jpfhir_terminology.json",
        "yj_tx_fragment.json",
        "medication-nocoded.yaml",
        "medis-disease-keyno.yaml",
        "mhlw-medication-usage-code.yaml",
        "jp-clins-eds-section-codes.yaml",
        "jp-clins-lab-uncoded.yaml",
        "jp-condition-severity.yaml",
        "jp-document-codes.yaml",
        "jp-medication-ingredient-strength-type.yaml",
        "jp-jfagy-food-allergen.yaml",
        "jp-jfagy-medication-allergen.yaml",
        "jp-jfagy-medication-allergen-gcm.yaml",
        "jp-jfagy-nonfood-nonmedication-allergen.yaml",
    }
)

# Registry files whose name starts with jp- and that clinosim wrote itself (no owner text).
_CLINOSIM_OWNED = frozenset({"jp-care-level.yaml", "jp_medication_dosage_ecs.yaml"})

# Display texts that were in the removed files (a sample of the longest, one in five); none may be in a data file or a
# Python source of the package. Written here, not in the package.
_EXTRACT_TEXTS = (
    "アスパラギン酸アミノトランスフェラーゼ(AST)",
    "保険者以外が行う特定健診等に相当する健診",
    "広域連合保健事業問診結果セクション",
    "未標準化コード項目(JLAC)",
    "１日２回朝食後と就寝前　服用",
    "１日２回　１２時間毎　服用",
    "備考・連絡情報セクション",
    "退院時身体所見セクション",
    "C反応性蛋白(CRP)",
    "傷病名・主訴セクション",
    "CDA参照セクション",
    "入院中経過セクション",
    "培養同定(一般細菌)",
    "紹介元情報セクション",
    "１日１回就寝前　服用",
    "クレアチンキナーゼ",
    "医療機器セクション",
    "既往歴2(心血管)",
    "臨床経過セクション",
    "傷病が治癒・軽快",
    "現病歴セクション",
    "手術セクション",
    "傷病が増悪",
)


def test_no_removed_file_is_in_the_package() -> None:
    """No removed file name and no jpfhir-* / mhlw-checkup-* file is under clinosim/ (the wheel packs all of it)."""
    found = [
        str(p.relative_to(_CLINOSIM))
        for p in _CLINOSIM.rglob("*")
        if p.is_file()
        and (
            p.name in _REMOVED_NAMES
            or p.name.startswith(("jpfhir-", "mhlw-checkup-"))
            or (p.name.startswith("jp-") and p.suffix == ".yaml" and p.name not in _CLINOSIM_OWNED)
        )
    ]
    assert not found, found


def _code_text(path: Path) -> str:
    """The text a file carries as data: a YAML or JSON file without its comment lines, a Python file as its string
    literals other than docstrings (comments and docstrings only name a section; they are not an extract)."""
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".py":
        tree = ast.parse(text)
        docstrings = {
            id(node.body[0].value)
            for node in ast.walk(tree)
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            and node.body
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
        }
        return "\n".join(
            n.value
            for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings
        )
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def test_no_extract_text_is_in_the_package() -> None:
    """None of the sampled display texts of the removed files is in a data file or a string literal of clinosim/."""
    hits = []
    for p in sorted(_CLINOSIM.rglob("*")):
        if p.suffix not in {".yaml", ".json", ".py"} or not p.is_file():
            continue
        text = _code_text(p)
        hits += [f"{p.relative_to(_CLINOSIM)}: {t}" for t in _EXTRACT_TEXTS if t in text]
    assert not hits, hits


def test_every_bound_system_names_a_package_of_its_source() -> None:
    """Each entry of fetched_systems.yaml names a fetch-required source of Japan and a package that source lists."""
    sources = {s.id: s for s in load_sources().sources}
    for key, binding in _load_fetched_bindings().items():
        for res in binding["resources"]:
            src = sources[res["source"]]
            assert src.distribution == "fetch-required" and "jp" in src.required_for, key
            assert any(p.id == res["package"] for p in src.packages), (key, res)
        assert key in system_keys()


def test_fetch_required_sources_feed_no_bundled_file() -> None:
    """A fetch-required source lists no registry file or snapshot (the manifest loader enforces it)."""
    for s in load_sources().sources:
        if s.distribution == "fetch-required":
            assert not s.registry and not s.snapshots, s.id


@pytest.mark.needs_fetched("jp-clins", "jp-core", "jp-echeckup", "jpfhir-terminology")
def test_every_bound_system_is_read_from_its_package_with_the_declared_uri() -> None:
    """Each bound system builds from its package and has the web address its package CodeSystem declares."""
    from clinosim.codes.loader import _BUILTIN_URIS, code_system

    for key, binding in _load_fetched_bindings().items():
        cs = code_system(key)
        assert cs is not None and cs.codes, key
        if binding.get("kind") == "analyte5":
            continue  # JLAC10: one registered URI over several package CodeSystems
        res = binding["resources"][0]
        url = fetched.load_table(res["source"], res["file"], res["package"]).get("url")
        assert url == _BUILTIN_URIS[key], (key, url)


def test_the_stop_message_names_every_jp_source(tmp_path: Path) -> None:
    """With nothing fetched, Japan's preflight lists the five sources and the fetch command."""
    with pytest.raises(fetched.FetchedContentMissingError) as err:
        fetched.check_fetched_content("jp", cache=tmp_path)
    text = str(err.value)
    for sid in ("jlac10", "jp-clins", "jp-core", "jp-echeckup", "jpfhir-terminology"):
        assert sid in text
    assert "clinosim terminology fetch --country jp" in text
