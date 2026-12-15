"""JLAC10 analyte-code integrity (AD-57).

Guards against fabricated / mismapped codes: key analytes must map to the exact codes confirmed against the
JSLM JLAC10 master v137, and every JP-mapped analyte code is either listed in the JLAC10 CodeSystems of the
fetched jpfhir-terminology package or named below as an analyte the package does not list (the package carries
the JP-CLINS core and infection laboratory sets, not the whole master). The names are read from the package
(issue 4927); clinosim holds no copy of them.
"""

from pathlib import Path

import pytest

import clinosim
from clinosim.codes import code_exists, lookup
from clinosim.datafiles import load_data_yaml

_ROOT = Path(clinosim.__file__).parent
pytestmark = pytest.mark.needs_fetched("jpfhir-terminology")

# Analytes of the clinosim mappings that the JLAC10 CodeSystems of jpfhir-terminology 2.2606.0 do not list.
_NOT_IN_PACKAGE = frozenset(
    "2A010 2A020 2A040 2A160 2B100 2Z010 3B015 3D045 3E010 3G125 3H025 3H040 3H050 3H055 3H060 8A065 4A055 5C094 5C215"
    " 6B010 6C010 3Z040 3L005 3M205 3L970 3L320".split()
)


def _missing(codes) -> dict:
    return {k: c for k, c in codes.items() if not code_exists("jlac10", c, exact=True) and c not in _NOT_IN_PACKAGE}


_JP_MAP = load_data_yaml(_ROOT / "locale/jp/code_mapping_lab.yaml")
_JP_MICRO_SUS_MAP = load_data_yaml(_ROOT / "locale/jp/code_mapping_microbiology_susceptibility.yaml")


@pytest.mark.unit
class TestJLAC10Integrity:
    def test_every_mapped_code_exists(self):
        assert not _missing(_JP_MAP), (
            f"JP lab codes absent from the package and from the known list: {_missing(_JP_MAP)}"
        )

    def test_the_known_absent_list_is_current(self):
        stale = sorted(c for c in _NOT_IN_PACKAGE if code_exists("jlac10", c, exact=True))
        assert not stale, f"now listed by the package, remove from _NOT_IN_PACKAGE: {stale}"

    def test_no_microbiology_codes_used_for_chemistry(self):
        """Regression: blood gas must not reuse the 6A0xx microbiology range."""
        for analyte in ("pH", "pCO2", "pO2", "HCO3"):
            assert not _JP_MAP[analyte].startswith("6A"), f"{analyte} mapped to a microbiology code {_JP_MAP[analyte]}"

    @pytest.mark.parametrize(
        "analyte,code",
        [
            ("Na", "3H010"),
            ("K", "3H015"),
            ("Cl", "3H020"),
            ("Ca", "3H030"),
            ("Hb", "2A030"),
            ("Hct", "2A040"),
            ("BUN", "3C025"),
            ("T_Bil", "3J010"),
            ("LDH", "3B050"),
            ("Lactate", "3E010"),
            ("BNP", "4Z271"),
            ("PCT", "5C215"),
            ("pH", "3H050"),
            ("pCO2", "3H055"),
            ("pO2", "3H060"),
            ("HCO3", "3G125"),
            ("Troponin_I", "5C094"),
            ("CK_MB", "3B015"),
            ("TSH", "4A055"),
            ("ESR", "2Z010"),
            ("LDL", "3F077"),
            ("HDL", "3F070"),
            ("TG", "3F015"),
            ("TC", "3F050"),
            # --- Coagulation panel (LOINC 24373-3) additions; JSLM v137 verified.
            # NOTE on PT: JLAC10 analyte codes capture the analyte only — PT seconds
            # and PT-INR share `2B030` "プロトロンビン時間" because the result-
            # representation distinction lives in the 17-char full code's result-
            # identifier segment, not the 5-char analyte code. LOINC by contrast
            # uses distinct codes (5902-2 PT, 6301-6 PT-INR).
            ("APTT", "2B020"),
            ("PT", "2B030"),
            ("PT_INR", "2B030"),
            ("Fibrinogen", "2B100"),
            # --- Phase 2a addition (JSLM v137 row 2B140: D-Dダイマー / D-D dimer)
            ("D_dimer", "2B140"),
        ],
    )
    def test_verified_codes(self, analyte, code):
        """Codes confirmed against the JSLM JLAC10 master v137."""
        assert _JP_MAP[analyte] == code

    def test_display_resolves_from_the_package(self):
        assert lookup("jlac10", "3H010", "ja").endswith("(Na)")
        assert lookup("jlac10", "3H010", "en") == "Na"
        assert lookup("jlac10", "5C094", "ja") == ""  # not in the package: no text, the caller names the test


_JP_MICRO_MAP = load_data_yaml(_ROOT / "locale/jp/code_mapping_microbiology.yaml")


@pytest.mark.unit
class TestMicrobiologyJLAC10Integrity:
    def test_every_mapped_code_exists(self):
        assert not _missing(_JP_MICRO_MAP)

    def test_all_four_specimens_mapped(self):
        assert set(_JP_MICRO_MAP) == {"blood", "urine", "sputum", "wound"}

    def test_verified_code(self):
        """JLAC10 has one generic culture-identification analyte code (6B010),
        not per-specimen codes — the specimen distinction lives in the 17-digit
        full code's material segment, which clinosim does not model. Verified
        against JSLM JLAC10 master v137, category 6B (微生物学的検査/培養同定検査),
        2026-07-04."""
        assert all(code == "6B010" for code in _JP_MICRO_MAP.values())

    def test_display_is_left_to_the_caller(self):
        """The package lists no culture-identification analyte, so there is no text to read (issue 4927)."""
        assert lookup("jlac10", "6B010", "ja") == ""


@pytest.mark.unit
class TestMicrobiologySusceptibilityJLAC10Integrity:
    def test_every_mapped_code_exists(self):
        assert not _missing(_JP_MICRO_SUS_MAP)

    def test_all_ten_antibiotics_mapped(self):
        # Keys are the antibiotic_loinc values from microbiology.yaml's `antibiotics`
        # dict (the join key SusceptibilityResult already carries — no CIF schema
        # change needed, mirrors the culture-code fix's use of `specimen`).
        assert set(_JP_MICRO_SUS_MAP) == {
            "18864-9",
            "18878-9",
            "18895-3",
            "18879-7",
            "18906-8",
            "18928-2",
            # session 58 Issue #264: 18991-2 / 18949-0 / 18943-3 / 18996-1 were
            # retired from LOINC. Substitutes are the corresponding real
            # active LOINCs (verified against LOINC 2.82).
            "19000-9",  # was 18991-2 (Vancomycin Susc Isolate)
            "18970-4",  # was 18949-0 (Piperacillin+Tazobactam Susc Isolate)
            "18943-1",  # was 18943-3 (Meropenem Susc Isolate)
            "18998-5",  # was 18996-1 (Trimethoprim+Sulfamethoxazole Susc Isolate)
        }

    def test_verified_code(self):
        """JLAC10 has one generic drug-susceptibility-test analyte code (6C010),
        not per-drug codes — the drug distinction lives in the 17-digit full
        code's result-identifier segment, which clinosim does not model.
        Verified against JSLM JLAC10 master v137, category 6C
        (微生物学的検査/薬剤感受性検査), 2026-07-04."""
        assert all(code == "6C010" for code in _JP_MICRO_SUS_MAP.values())

    def test_display_is_left_to_the_caller(self):
        assert lookup("jlac10", "6C010", "ja") == ""  # not in the package (issue 4927)
