"""Cross-system code-data integrity (AD-57 data-quality review).

Guards the codes/data/*.yaml against the two classes of defect found during the
CIF/FHIR data-quality review: duplicate YAML keys (silently last-wins, with
conflicting display text) and verbose LOINC long-names leaking into `display`.
"""

import re
from collections import Counter
from pathlib import Path

import pytest

import clinosim
from clinosim.codes.loader import code_system
from clinosim.datafiles import load_data_yaml

_DATA = Path(clinosim.__file__).parent / "codes" / "data"
_LOCALE = Path(clinosim.__file__).parent / "locale"


def _raw_code_keys(path: Path) -> list[str]:
    """Code keys as written in the file (pre-dedup), to catch duplicate keys."""
    keys, in_codes = [], False
    for ln in path.read_text().splitlines():
        if re.match(r"^codes:\s*$", ln):
            in_codes = True
            continue
        if in_codes and re.match(r"^  [^ #].*:\s*$", ln):
            keys.append(ln.strip().rstrip(":"))
    return keys


@pytest.mark.unit
@pytest.mark.parametrize("path", sorted(_DATA.glob("*.yaml")), ids=lambda p: p.name)
class TestCodeSystemFiles:
    def test_no_duplicate_keys(self, path):
        dups = {k: c for k, c in Counter(_raw_code_keys(path)).items() if c > 1}
        assert not dups, f"{path.name} has duplicate code keys (last-wins bug): {dups}"

    def test_every_code_has_english(self, path):
        if path.name == "snomed-ct.yaml":
            pytest.skip(
                "identifiers only: SNOMED CT text is the user's fetched content, never a file of the repository"
            )
        if path.name == "icd-10.yaml":
            pytest.skip("codes only: the names are the owners' files the user fetches (test_fetched_content_4930.py)")
        if path.name in {"cvx.yaml", "us-core-category.yaml", "us-core-documentreference-category.yaml"}:
            pytest.skip("the English text is the owner's, read from the file bundled unmodified (upstream-files spec)")
        codes = load_data_yaml(path).get("codes", {})
        if path.name.startswith("hl7-") or path.name in {"icd-10-cm.yaml", "loinc.yaml"}:
            # the English display is the owner's (HL7's, CDC's, Regenstrief's), read from the file bundled unmodified;
            # the codes the FY2027 CDC file does not list keep an `en` of their own (test_icd10cm_unmodified_4951.py)
            system = code_system(path.stem)
            assert system is not None
            no_en = [c for c in codes if not (system.codes.get(str(c)) or {}).get("en")]
            assert not no_en, f"{path.name}: the owner's file has no display for {no_en}"
            return
        no_en = [c for c, e in codes.items() if not (isinstance(e, dict) and e.get("en"))]
        assert not no_en, f"{path.name} codes missing `en`: {no_en}"


@pytest.mark.unit
class TestDrugMapping:
    """RxNorm drug-mapping integrity (CODES-6/CODES-7). Mirrors the LOINC guard:
    every emitted RxCUI must resolve in rxnorm.yaml, and no two distinct drugs may
    share a CUI (the Amoxicillin/Clavulanate + Azithromycin -> 18631 collision)."""

    def test_us_mapped_rxcuis_present(self):
        rxnorm = load_data_yaml(_DATA / "rxnorm.yaml")["codes"]
        us = load_data_yaml(_LOCALE / "us/code_mapping_drug.yaml")
        missing = {n: c for n, c in us.items() if c not in rxnorm}
        assert not missing, f"US-mapped RxCUIs absent from rxnorm.yaml: {missing}"

    def test_no_two_drugs_share_a_rxcui(self):
        us = load_data_yaml(_LOCALE / "us/code_mapping_drug.yaml")
        by_code: dict[str, list[str]] = {}
        for name, code in us.items():
            by_code.setdefault(code, []).append(name)
        # Issue #1994: deliberate alias sets where multiple sim display
        # names (route-qualified, dose-qualified, case variants, slash
        # forms, brand aliases, class-term representatives) share one
        # canonical RxCUI. The guard still catches accidental cross-drug
        # collisions — a new drug landing on an in-use CUI without being
        # listed here will still fail the test.
        _alias_sets: dict[str, set[str]] = {
            "19711": {  # Amoxicillin/Clavulanate — case + dose variants
                "Amoxicillin/Clavulanate",
                "Amoxicillin/clavulanate",
                "Amoxicillin/clavulanate 500/125mg",
                "Amoxicillin/clavulanate 875/125mg",
            },
            "74169": {  # Piperacillin/Tazobactam — + "Broad spectrum antibiotic" class representative
                "Piperacillin/Tazobactam",
                "Broad spectrum antibiotic",
            },
            "7804": {  # Oxycodone — + Oxycodone/Acetaminophen slash-form (opioid IN pin)
                "Oxycodone",
                "Oxycodone/Acetaminophen",
            },
            "435": {  # Albuterol / Salbutamol — + Nebulized variants
                "Salbutamol",
                "Nebulized salbutamol",
                "Nebulized salbutamol 2.5mg",
                "Nebulized Salbutamol",
            },
            "253182": {  # Insulin, regular, human — sliding-scale display alias (Issue #2150: was 5856, not current)
                "Regular insulin",
                "Sliding scale insulin",
            },
            "284635": {  # Fluticasone/Salmeterol — + "ICS/LABA inhaler" class representative (Issue #2150: was 108761)
                "Fluticasone/Salmeterol",
                "ICS/LABA inhaler",
            },
            "313002": {  # NS (Sodium Chloride 0.9%) — + IV normal saline variants + Crystalloid representative
                "NS",
                "IV normal saline",
                "IV normal saline 500mL",
                "IV normal saline 1000mL",
                "IV normal saline 1L",
                "Crystalloid",
            },
            "1851": {  # Butylscopolamine (Buscopan) — brand + dose variants
                "Buscopan",
                "Buscopan 10mg",
                "Buscopan 20mg",
            },
            "8308": {  # Phytonadione ingredient — + the newborn IM injection name (Issue #3595)
                "Phytonadione",
                "Vitamin K1 (phytonadione)",
            },
            "730781": {  # 3 % sodium chloride injection — unspecified + 3 % hypertonic saline (Issue #2152)
                "Hypertonic Saline",
                "Hypertonic saline",
                "Hypertonic saline 3%",
            },
        }
        collisions = {}
        for code, names in by_code.items():
            if len(names) <= 1:
                continue
            allowed = _alias_sets.get(code)
            if allowed is not None and set(names) <= allowed:
                continue
            collisions[code] = names
        assert not collisions, f"distinct drugs mapped to the same RxCUI: {collisions}"


@pytest.mark.unit
class TestLoincDisplay:
    def test_us_mapped_codes_present_and_clean(self):
        """Guard: every LOINC code emitted for a US-mapped analyte MUST be
        registered in loinc.yaml. Historically this test also enforced a
        "clean clinical short name" invariant (no LONG_COMMON_NAME
        `[Mass/volume] in Serum or Plasma` fragments), but under strict HAPI
        validation the LONG_COMMON_NAME is the CodeSystem canonical for
        LOINC and clinosim must emit it to pass tx=8181 validation
        (Issue #380 / session 66). The clean-name invariant conflicted
        with spec conformance, so it was removed here; `text` field on
        Observation.code carries the human-readable label instead.
        """
        loinc = load_data_yaml(_DATA / "loinc.yaml")["codes"]
        us = load_data_yaml(_LOCALE / "us/code_mapping_lab.yaml")
        missing = {n: c for n, c in us.items() if c not in loinc}
        assert not missing, f"US-mapped LOINC codes absent from loinc.yaml: {missing}"
