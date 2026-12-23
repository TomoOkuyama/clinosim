"""Every emitted procedure code is registered, and every JP code is the
支払基金 診療行為マスター code its display names (Issue #2340)."""

from __future__ import annotations

from pathlib import Path

import pytest

import clinosim
from clinosim.codes.procedures import bedside_procedures
from clinosim.datafiles import load_data_yaml
from clinosim.modules.output.fhir_r4.procedures.procedures import _build_procedure

pytestmark = pytest.mark.unit

_ROOT = Path(clinosim.__file__).parent
_KCODES = load_data_yaml(_ROOT / "codes/data/k-codes.yaml")["codes"]
_CPT = load_data_yaml(_ROOT / "codes/data/cpt.yaml")["codes"]
_MASTER_NAMES = load_data_yaml(_ROOT / "codes/data/k-codes.yaml")["master_names"]


def _yaml(rel: str) -> dict:
    return load_data_yaml(_ROOT / rel)


def test_every_code_has_one_source_of_its_japanese_name() -> None:
    """A code's Japanese name is the master row ``master_names`` selects, or a wording of clinosim's own in the
    registry (``ja``); never both, never neither."""
    both = sorted(set(_MASTER_NAMES) & {c for c, e in _KCODES.items() if e.get("ja")})
    neither = sorted(c for c, e in _KCODES.items() if not e.get("ja") and c not in _MASTER_NAMES)
    unknown = sorted(set(_MASTER_NAMES) - set(_KCODES))
    assert not (both or neither or unknown), (both, neither, unknown)


@pytest.mark.needs_fetched("ssk-medical-procedures")
@pytest.mark.parametrize("code", sorted(_MASTER_NAMES))
def test_jp_display_is_the_master_name(code: str) -> None:
    """The master row selected for the code is a row of that code (its 点数表区分番号, or its section letter, number and
    branch), and its name, less the trailing groups ``strip`` drops, is the Japanese display."""
    from clinosim.codes import ssk, upstream
    from clinosim.codes.loader import display

    row_id = _MASTER_NAMES[code]["row"]
    row = upstream.table("ssk-medical-procedures", keys=[row_id]).get(row_id)
    assert row, f"{code}: the master has no row {row_id}"
    assert code in ssk.row_codes(row), (code, row_id, ssk.row_codes(row))
    assert display("k-codes", code, "ja") == ssk.strip_groups(row["name"], _MASTER_NAMES[code].get("strip", 0))


def _emitted_codes() -> set[tuple[str, str]]:
    out: set[tuple[str, str]] = set()
    for e in bedside_procedures():
        out |= {("US", str(e.get("cpt") or "")), ("JP", str(e.get("k_code") or ""))}
    for country in ("us", "jp"):
        for code in _yaml(f"locale/{country}/code_mapping_procedure.yaml").values():
            out.add((country.upper(), str(code)))
    peri = _yaml("locale/shared/perinatal.yaml")
    for proc in (peri["procedure"], peri["cesarean"]["procedure"], peri["abortion"]["procedure"]):
        out |= {("US", str(proc.get("us_code") or "")), ("JP", str(proc.get("jp_code") or ""))}
    # Issue #3568: one administration procedure per route (an oral regimen has none).
    for route in _yaml("locale/shared/chemo_regimens.yaml")["administration"].values():
        chemo = route["procedure"]
        if chemo:
            out |= {("US", str(chemo["us_code"])), ("JP", str(chemo["jp_code"]))}
    for path in (_ROOT / "modules/disease/reference_data").glob("*.yaml"):

        def walk(x: object) -> None:
            if isinstance(x, dict):
                for key, country in (("procedure_code_us", "US"), ("procedure_code_jp", "JP")):
                    if isinstance(x.get(key), str):
                        out.add((country, x[key]))
                for v in x.values():
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)

        walk(load_data_yaml(path))
    # Imaging and chronic follow-up (Issue #2390).
    sites = _yaml("modules/imaging/reference_data/body_sites.yaml")

    def walk_sites(x: object) -> None:
        if isinstance(x, dict):
            if isinstance(x.get("cpt"), str):
                out.add(("US", x["cpt"]))
            if isinstance(x.get("jp_k_code"), str):
                out.add(("JP", x["jp_k_code"]))
            for v in x.values():
                walk_sites(v)

    walk_sites(sites)
    followup = _yaml("locale/shared/chronic_followup.yaml")

    def walk_followup(x: object) -> None:
        if isinstance(x, dict):
            for key, country in (("code", "US"), ("us_code", "US"), ("jp_code", "JP")):
                if isinstance(x.get(key), str) and x.get(key):
                    out.add((country, x[key]))
            for v in x.values():
                walk_followup(v)
        elif isinstance(x, list):
            for v in x:
                walk_followup(v)

    walk_followup(followup)
    # Procedures of the scheduled-visit protocols (Issue #2870).
    for path in (_ROOT / "modules/encounter/reference_data").glob("*.yaml"):
        for proc in load_data_yaml(path).get("procedures") or []:
            out |= {("US", str(proc.get("code") or "")), ("JP", str(proc.get("jp_code") or ""))}
    return {(c, code) for c, code in out if code}


def test_every_emitted_procedure_code_is_registered() -> None:
    missing = sorted(
        (country, code) for country, code in _emitted_codes() if code not in (_KCODES if country == "JP" else _CPT)
    )
    assert not missing, missing


@pytest.mark.parametrize(
    ("proc_type", "jp", "us"),
    [
        ("urinary_catheter", "J063", "51702"),  # D002 is urine sediment
        ("lumbar_puncture", "D403", "62270"),
        ("thoracentesis", "J008", "32555"),
        ("paracentesis", "J010", "49083"),
        ("chest_tube", "J019", "32551"),
        ("arterial_line", "D225", "36620"),
        ("nasogastric_tube", "J034-2", "43752"),  # J034 is the ileus long tube
        ("ileus_tube_placement", "J034", "44500"),
        ("cardioversion", "J047", "92960"),  # K599 is ICD implantation
        ("ecg_12lead", "D208", "93000"),
        ("short_arm_splint", "J122", "29125"),  # 29075 is a cast
        ("craniotomy_hematoma_evacuation", "K1643", "61313"),
        ("iv_line", "", "36000"),
        ("oxygen_therapy", "J024", ""),
    ],
)
def test_catalog_codes(proc_type: str, jp: str, us: str) -> None:
    entry = next(e for e in bedside_procedures() if e["type"] == proc_type)
    assert (str(entry.get("k_code") or ""), str(entry.get("cpt") or "")) == (jp, us)


def test_uncoded_jp_delivery_has_no_empty_coding() -> None:
    """正常分娩 has no K-code: the JP Procedure carries a Japanese text and no
    coding with ``code: ""``; no CPT coding either (Issue #3009)."""
    proc = {
        "procedure_type": "delivery",
        "procedure_id": "p1",
        "encounter_id": "e1",
        "procedure_code": "",
        "procedure_code_jp": "",
        "procedure_code_us": "59400",
    }
    res = _build_procedure(proc, "pt1", 0, "JP")
    codings = res["code"].get("coding", [])
    assert all(c["code"] for c in codings)
    assert [c["code"] for c in codings if c["system"] == "http://www.ama-assn.org/go/cpt"] == []
    assert res["code"]["text"] == _CPT["59400"]["ja"]


def test_jp_procedure_without_a_k_code_is_recorded_and_emitted_without_an_empty_code() -> None:
    """A JP peripheral IV has no fee code; it is still a ProcedureRecord, and
    its Procedure carries the catalog name and no coding (no CPT on JP,
    Issue #3009)."""
    from datetime import datetime

    import numpy as np

    from clinosim.modules.procedure.engine import generate_bedside_procedures

    found = []
    for seed in range(40):
        procs = generate_bedside_procedures(
            "P1",
            "E1",
            "chest_pain_noncardiac",
            datetime(2025, 3, 1, 10),
            "severe",
            np.random.default_rng(seed),
            country="JP",
            performer_id="DR-1",
        )
        found += [p for p in procs if p.procedure_type == "iv_line"]
    assert found
    rec = found[0]
    assert (rec.procedure_code, rec.procedure_code_jp, rec.procedure_code_us) == ("", "", "36000")
    res = _build_procedure(
        {
            "procedure_type": "iv_line",
            "procedure_id": "p1",
            "encounter_id": "e1",
            "procedure_code": rec.procedure_code,
            "procedure_code_jp": rec.procedure_code_jp,
            "procedure_code_us": rec.procedure_code_us,
        },
        "pt1",
        0,
        "JP",
    )
    assert res["code"]["text"] == "末梢静脈路確保"
    assert [c["code"] for c in res["code"].get("coding", [])] == []
