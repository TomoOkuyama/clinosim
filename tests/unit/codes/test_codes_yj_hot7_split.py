"""Unit tests for Issue #415: yj.yaml → yj.yaml + hot7.yaml split.

Pins:

- ``yj.yaml`` holds ONLY YJ12 codes (12-char format ``\\d{4}[0-9A-Z]{3}[A-Z]\\d{4}``);
  ``hot7.yaml`` holds ONLY HOT7 codes (7-digit format ``\\d{7}``). Neither
  contains codes matching the other's format.
- ``get_system_uri("yj")`` = capstandard YJ-code URI (unchanged).
- ``get_system_uri("hot7")`` = MEDIS master-HOT7 URI (unchanged from
  ``_BUILTIN_URIS``).
- ``lookup("yj", <HOT7 code>)`` falls through to ``hot7.yaml`` and
  returns the correct display, so existing emit consumers that call
  ``lookup(system_key_for("drug", "JP") = "yj", code, lang)`` continue
  to resolve display for both HOT7 and YJ12 codes without changes.
- ``lookup("hot7", <HOT7 code>)`` returns the display directly.
- ``lookup("yj", <YJ12 code>)`` returns the display directly (no fallthrough).
- Sibling fallback is display-only: ``get_system_uri`` is NEVER routed
  through siblings (each system keeps its own canonical URI).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from clinosim.codes import get_system_uri, lookup

pytestmark = pytest.mark.unit

_DATA_DIR = Path(__file__).parent.parent.parent.parent / "clinosim" / "codes" / "data"
_YJ_FILE = _DATA_DIR / "yj.yaml"
_HOT7_FILE = _DATA_DIR / "hot7.yaml"

_HOT7_PATTERN = re.compile(r"^\d{7}$")
_YJ12_PATTERN = re.compile(r"^\d{4}[0-9A-Z]{3}[A-Z]\d{4}$")


def _load(path: Path) -> dict:
    with path.open() as f:
        return yaml.safe_load(f)


# ────────────────────────────────────────────────────────────────────
# File separation


class TestFileSeparation:
    def test_yj_yaml_only_holds_yj12_codes(self):
        d = _load(_YJ_FILE)
        codes = list((d.get("codes") or {}).keys())
        assert len(codes) > 0, "yj.yaml must not be empty"
        non_yj12 = [c for c in codes if not _YJ12_PATTERN.match(c)]
        assert not non_yj12, f"yj.yaml MUST only hold YJ12 codes. Non-YJ12 codes found: {non_yj12[:5]}"

    def test_hot7_yaml_registers_no_yj_prefixes(self):
        """Issue #2347: every 7-digit code hot7.yaml held was the first seven
        characters of a YJ code (the MHLW ingredient prefix), not a MEDIS
        HOT7 number. JP drug codes are now full YJ codes from the drug
        catalog, and hot7.yaml registers none until verified HOT codes land."""
        assert not (_load(_HOT7_FILE).get("codes") or {})

    def test_yj_and_hot7_registries_do_not_overlap(self):
        yj = set((_load(_YJ_FILE).get("codes") or {}).keys())
        hot7 = set((_load(_HOT7_FILE).get("codes") or {}).keys())
        overlap = yj & hot7
        assert not overlap, f"yj.yaml and hot7.yaml MUST NOT overlap: {overlap}"

    def test_split_preserves_total_count(self):
        """Session 81 split moved 106 HOT7 codes out and left 59 YJ12
        codes. Issue #1233 (2026-09-10): +17 real MEDIS YJ codes for
        oncology / endocrine / supplements to cure JP p=10k NOCODED
        residual → 76 YJ12. If a future PR adds/removes drug data these
        counts change — update this test with the new totals rather than
        removing the pin (the counts document the split's intent).

        History since v0.6.1 (s107 continued):
        - #1296 (SSRI): +3 (Sertraline / Escitalopram / Paroxetine) → 109.
        - #1297 (C-section intraop bundle): +4 (Oxytocin / Bupivacaine /
          Ketorolac / Ondansetron) → 113. Ketorolac + Ondansetron were
          already referenced from the JP `code_mapping_drug.yaml` but
          missing from hot7 display; that backfill is what took the
          count to 113 rather than 111.
        - #1281 second follow-up (SNRI+atypical antidepressants): +1
          Fluvoxamine (1179038). Duloxetine / Venlafaxine / Mirtazapine
          JP YJ codes deferred until per-code verification lands. → 114.
        - #1280 sub-C (chemo drug catalog expansion): +5 (Gemcitabine
          4224400 / Irinotecan 4240401 / Nab-paclitaxel 4291423 /
          Temozolomide 4291023 / BCG 6323400). All PMDA-approved
          oncology drugs. Regimen wiring for C22 / C25 / C67 / C71
          deferred to follow-up. → 119.
        - #2134 (YJ class codes naming another drug): entries re-keyed to
          the correct classes; −2 (Ketorolac 1149029 — not marketed in
          Japan; 6139002 — a tebipenem class labelled meropenem), +4
          (Duloxetine 1179052, Ampicillin 6131400, Norepinephrine
          2451401, Morphine 8114401) → 121.
        - #2136 (JP NOCODED drugs + JP alternatives for drugs not marketed
          in Japan): +20 (incl. S-1 4229101) → 141.
        - #2140 (schizophrenia): +4 second-generation antipsychotics → 145.
        - #2142 (bipolar disorder): +3 mood stabilizers → 148.
        - #2148 (psychotic / manic crisis): +1 haloperidol injection → 149.
        - #2155 (ED discharge prescriptions): +6 (Cetirizine / Hydroxyzine /
          Loperamide / Sumatriptan / Naproxen / Dextromethorphan) → 155.
        - #2347: the 155 "HOT7" codes were YJ ingredient prefixes; all removed
          (hot7 → 0). The drug catalog's full YJ products are registered in
          yj.yaml with their MHLW product names (yj → 255; #2351 adds four IV products → 259).
        - #2423: imipenem/cilastatin and rebamipide → 261.
        - #3013: +7 JP products (midazolam / lidocaine / butylscopolamine /
          diphenhydramine injections, sodium polystyrene sulfonate, tetanus
          toxoid, mannitol) → 268.
        - #3232: 50% dextrose injection (hyperkalemia insulin-glucose) → 269.
        - #3264: pediatric asthma controllers (budesonide inhalation suspension, fluticasone propionate pMDI) → 271.
        - #3896: fidaxomicin (Dafclir tablets 200 mg, 6119001F1025) → 272.
        - #4297: +100 other strengths of the catalog drugs' tablets and capsules
          (yj_strengths.yaml, selected by the dose) → 372.
        - #4297 (adult lamotrigine strengths): +2 → 374.
        - #4426: thiamine injection (50 mg ampoule) → 375.
        - #4306: andexanet alfa and IV vitamin K injections → 377.
        - #4655: epoetin alfa injection (hemodialysis visit) → 378.
        - #4671: heparin sodium injection → 379.
        - #4878: dexamethasone, palonosetron, aprepitant and fosaprepitant (the antiemetic premedication) → 383.
        - #4978: 31 vaccine products (JP Immunization.vaccineCode); the tetanus toxoid 6322400X2072, deleted from
          the MEDIS master, replaced by its successor → 413.
        - #4928: only codes the bundled 薬価基準収載品目リスト holds are kept: 55 codes the list does not hold are
          replaced by listed products of the same ingredient, dosage form and strength (9 of them were already
          registered, 25 vaccines without a price and one strength without a listed product are dropped), and 5
          products keyed by the old master's code take the list's own code → 378.
        - #4692: ニコチネルTTS30 and チャンピックス錠1mg (smoking cessation) → 380.
        - #4694: アルツディスポ関節注25mg (sodium hyaluronate, the Japanese knee injection) → 381.
        """
        yj_n = len(_load(_YJ_FILE).get("codes") or {})
        hot7_n = len(_load(_HOT7_FILE).get("codes") or {})
        assert yj_n == 381, f"yj.yaml YJ12 count expected 381, got {yj_n}"
        assert hot7_n == 0, f"hot7.yaml HOT7 count expected 0, got {hot7_n}"


# ────────────────────────────────────────────────────────────────────
# URIs


class TestSystemUris:
    def test_yj_uri_is_capstandard(self):
        assert get_system_uri("yj") == "http://capstandard.jp/iyaku.info/CodeSystem/YJ-code"

    def test_hot7_uri_is_medis(self):
        assert get_system_uri("hot7") == "http://medis.or.jp/CodeSystem/master-HOT7"

    def test_sibling_fallback_does_not_leak_uri(self):
        """URIs are per-system and MUST NOT flow through the display
        fallback. If a future refactor accidentally makes ``yj``'s URI
        return HOT7's (or vice versa), this catches it."""
        assert get_system_uri("yj") != get_system_uri("hot7")


# ────────────────────────────────────────────────────────────────────
# Backward-compat display lookup


class TestBackwardCompatLookup:
    def test_yj_key_still_resolves_yj12_code(self):
        # Ampicillin/Sulbactam YJ12 code — stays in yj.yaml
        assert lookup("yj", "6139504G1028", "ja") == "ユナシン－Ｓキット静注用１．５ｇ"

    def test_hot7_key_does_not_resolve_yj12_code(self):
        """Sibling fallback is directional (yj → hot7), NOT the reverse.
        A YJ12 code queried via ``"hot7"`` MUST NOT resolve because
        that would let a caller mislabel a YJ12 code as HOT7."""
        # Unresolved: empty, never the code (Issue #2416).
        assert lookup("hot7", "6139504G1028", "ja") == ""

    def test_unknown_code_returns_empty(self):
        """Unknown code through the yj → hot7 chain returns "" (no crash, and
        never the code; Issue #2416)."""
        assert lookup("yj", "9999999", "ja") == ""
