"""Coverage invariant: every diagnosis code the simulator can emit resolves to an
authoritative display entry in the code-system data (no prefix-fallback, no fabrication).

clinosim's codes/data/*.yaml are an intentional *subset* of each registry (only what the
simulator generates — see codes/README.md). This test enforces the implicit contract that
the subset is *closed over what is actually emittable*:

  - US path: code_mapping_diagnosis(US).get(C, C) must be an exact key in icd-10-cm.yaml.
  - JP path: code_mapping_diagnosis(JP).get(C, C) must be an exact key in icd-10.yaml
    (true WHO ICD-10 — JP no longer relies on ICD-10-CM cross-fallback; see AD/PR for
    JP WHO-granularity migration).

C ranges over every disease icd_codes (primary + variants), every encounter icd_code and
per-country diagnosis_variants code, the differential tables, family history, the locale
chronic prevalence and comorbidity tables, chronic follow-up, the Python-written lifestyle
codes, perinatal codes, the longitudinal onset events, stroke sequelae and implied chronic
codes, the unknown-condition and HAI rule tables (Issue #3327),
plus every value (mapped target) in either diagnosis map.

Regression guard for the "used-but-missing ICD code" gap (I21.2, I50.0, K57.11→K57.31, ...).
When you add a disease/encounter scenario, add its codes to codes/data and this test stays green.
"""

from __future__ import annotations

import glob
import os
import re

import pytest
import yaml

pytestmark = pytest.mark.unit

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "..")


def _codes(rel: str) -> set[str]:
    with open(os.path.join(ROOT, rel)) as f:
        return set((yaml.safe_load(f) or {}).get("codes", {}).keys())


def _map(rel: str) -> dict[str, str]:
    with open(os.path.join(ROOT, rel)) as f:
        return yaml.safe_load(f) or {}


def _emittable_internal_codes() -> set[str]:
    codes: set[str] = set()
    for fp in glob.glob(os.path.join(ROOT, "clinosim/modules/disease/reference_data/*.yaml")):
        d = yaml.safe_load(open(fp)) or {}
        ic = d.get("icd_codes", {})
        for entry in d.get("secondary_diagnosis") or []:
            codes.add(entry["code"])
        if isinstance(ic, dict):
            if ic.get("primary"):
                codes.add(ic["primary"])
            for v in ic.get("variants", []) or []:
                if isinstance(v, dict) and v.get("code"):
                    codes.add(v["code"])
    for fp in glob.glob(os.path.join(ROOT, "clinosim/modules/encounter/reference_data/*.yaml")):
        d = yaml.safe_load(open(fp)) or {}
        if d.get("icd_code"):
            codes.add(d["icd_code"])
    return codes


def _encounter_variant_codes(country: str) -> set[str]:
    """Per-country codes of the encounter protocols' ``diagnosis_variants``
    (Issue #3279): each variant holds the code in that country's system."""
    codes: set[str] = set()
    for fp in glob.glob(os.path.join(ROOT, "clinosim/modules/encounter/reference_data/*.yaml")):
        d = yaml.safe_load(open(fp)) or {}
        for v in d.get("diagnosis_variants") or []:
            codes.add(v["codes"][country])
    return codes


def _external_cause_codes(country: str) -> set[str]:
    """Per-country external-cause codes of the disease protocols (Issue #3258)."""
    codes: set[str] = set()
    for fp in glob.glob(os.path.join(ROOT, "clinosim/modules/disease/reference_data/*.yaml")):
        d = yaml.safe_load(open(fp)) or {}
        for entry in (d.get("external_cause") or {}).get(country) or []:
            codes.add(entry["code"])
    return codes


def _engine_differential_codes() -> set[str]:
    """ICD codes in the built-in differential/progression tables (3rd emittable source:
    working/discharge diagnoses) loaded from diagnosis/reference_data."""
    fp = os.path.join(ROOT, "clinosim/modules/diagnosis/reference_data/builtin_differentials.yaml")
    data = yaml.safe_load(open(fp)) or {}
    codes: set[str] = set()
    for rows in data.get("differentials", {}).values():
        for entry in rows:
            if entry.get("icd_code"):
                codes.add(entry["icd_code"])
    for rows in data.get("diagnosis_progression", {}).values():
        for row in rows:
            if len(row) >= 2 and row[1]:
                codes.add(row[1])
    return codes


def _family_history_codes() -> set[str]:
    """ICD codes in the family_history condition prevalence table (4th emittable
    source: FamilyMemberHistory.condition[]). Session 40 gap: I64 emitted from
    this channel had no icd-10-cm entry and no US mapping, so US FHIR fell back to
    "(display unavailable)". The coverage test now spans all four channels so any
    future family_history addition without a code registration fails at unit time.
    """
    fp = os.path.join(ROOT, "clinosim/modules/family_history/reference_data/family_history.yaml")
    data = yaml.safe_load(open(fp)) or {}
    return set((data.get("conditions") or {}).keys())


def _chronic_onset_and_sequela_codes() -> set[str]:
    """Chronic codes added to a person after population generation (10th
    emittable source, Issue #3327): the longitudinal onset events
    (``emits_icd``), the stroke sequela a disease adds at discharge
    (``sequela_code``: I69.1, I69.3) and the chronic codes a disease implies
    at admission (``implied_chronic_codes``). They become Condition codes and
    narrative diagnosis names like any other chronic condition."""
    codes: set[str] = set()
    for fp in glob.glob(os.path.join(ROOT, "clinosim/locale/shared/longitudinal/event/*.yaml")):
        d = yaml.safe_load(open(fp)) or {}
        if d.get("emits_icd"):
            codes.add(d["emits_icd"])
    for fp in glob.glob(os.path.join(ROOT, "clinosim/modules/disease/reference_data/*.yaml")):
        d = yaml.safe_load(open(fp)) or {}
        if d.get("sequela_code"):
            codes.add(d["sequela_code"])
        codes |= set(d.get("implied_chronic_codes") or [])
    return codes


def _rule_table_codes() -> set[str]:
    """Diagnosis codes of the simulator's rule tables (11th emittable source,
    Issue #3327): the unknown-condition admission / discharge codes
    (``diagnosis_rules.yaml``) and the hospital-acquired infection codes
    (``hai_codes.yaml``, US billable; JP folds them through
    code_mapping_diagnosis)."""
    codes: set[str] = set()
    fp = os.path.join(ROOT, "clinosim/simulator/reference_data/diagnosis_rules.yaml")
    rules = (yaml.safe_load(open(fp)) or {}).get("unknown_condition_codes") or {}
    for row in [rules.get("default") or {}, *(rules.get("by_pattern") or {}).values()]:
        codes |= {v for v in row.values() if isinstance(v, str)}
    fp = os.path.join(ROOT, "clinosim/modules/hai/reference_data/hai_codes.yaml")
    for row in ((yaml.safe_load(open(fp)) or {}).get("hai_codes") or {}).values():
        if isinstance(row, dict) and row.get("icd10_us_billable"):
            codes.add(row["icd10_us_billable"])
    return codes


_ICD_LIKE = re.compile(r"^[A-Z][0-9]{2}(\.[0-9A-Z]{1,4})?$")


def _perinatal_admission_codes() -> set[str]:
    """ICD codes emitted as delivery admission diagnoses (6th emittable
    source: perinatal.yaml admission_diagnosis_code drives the mother's
    delivery Encounter primary diagnosis in FHIR emit). Issue #1035:
    O80 was the sole perinatal admission code but had no icd-10.yaml /
    icd-10-cm.yaml entry, so 186 US + 157 JP Condition resources fell
    back to "(display unavailable)". The coverage sweep now spans this
    channel too."""
    fp = os.path.join(ROOT, "clinosim/locale/shared/perinatal.yaml")
    if not os.path.exists(fp):
        return set()
    data = yaml.safe_load(open(fp)) or {}
    codes: set[str] = set()

    def _walk(node: object) -> None:
        if isinstance(node, dict):
            for key, val in node.items():
                if key == "admission_diagnosis_code" and isinstance(val, str):
                    codes.add(val)
                else:
                    _walk(val)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    _walk(data)
    return codes


def _chronic_followup_codes() -> set[str]:
    """ICD codes emitted from the chronic_followup.yaml prevalence table
    (7th emittable source: chronic follow-up visits key on WHO/base
    codes like C15/C25/C67 which propagate to Condition.code on the
    followup Encounter). Issue #1035: C15/C25/C67 were emitted as bare
    base codes but had no icd-10.yaml entry, so JP fell back to
    "(display unavailable)" for 93 Condition resources.

    Underscore-prefixed keys (``_post_discharge``, ``_post_discharge_by_disease``)
    are private configuration sections, not ICD codes — filter them out.
    A followup entry only actually fires when the patient carries the
    chronic disease, so the effective per-country emittable set is the
    intersection with that country's locale chronic prevalence (see
    ``_locale_chronic_codes``); this helper returns the raw keys and
    callers intersect where needed."""
    fp = os.path.join(ROOT, "clinosim/locale/shared/chronic_followup.yaml")
    if not os.path.exists(fp):
        return set()
    data = yaml.safe_load(open(fp)) or {}
    if not isinstance(data, dict):
        return set()
    return {k for k in data if not k.startswith("_")}


def _locale_chronic_codes(country: str) -> set[str]:
    """ICD codes referenced in locale demographics (5th emittable source: chronic
    condition prevalence + comorbidity_correlations tables that drive population
    generation). Session 42 gap: 7 chronic codes were added to JP demographics.yaml
    (E79/H26/K59/I84/K74/M54/F32) but 4 (E79/H26/K59/I84) had no icd-10.yaml
    entry, so 49,391 Condition resources fell back to "(display unavailable)".
    The coverage test now spans all five channels so any locale demographics
    addition without a code registration fails at unit time.

    Scoped per-country: the simulator only reads demographics.yaml for the
    country under simulation, so JP-only chronic codes should not be tested
    against the US code system.
    """
    fp = os.path.join(ROOT, f"clinosim/locale/{country}/demographics.yaml")
    if not os.path.exists(fp):
        return set()
    data = yaml.safe_load(open(fp)) or {}
    codes: set[str] = set()
    # Issue #3327: the prevalence table is ``chronic_prevalence``; this read
    # ``chronic_conditions`` (a key demographics.yaml does not have), so the
    # chronic channel was empty and G35 reached JP output unregistered.
    chronic = data.get("chronic_prevalence") or {}
    if isinstance(chronic, dict):
        codes |= set(chronic.keys())
    # comorbidity_correlations: {source_icd: {target_icd: multiplier}} — both
    # source and target are emittable.
    corr = data.get("comorbidity_correlations") or {}
    if isinstance(corr, dict):
        for src, targets in corr.items():
            codes.add(src)
            if isinstance(targets, dict):
                codes |= set(targets.keys())
    return codes


def _lifestyle_codes() -> set[str]:
    """ICD codes the simulator writes outside the disease and locale tables (8th emittable source,
    Issue #3010): the chronic code a level of a person attribute brings (``derived_conditions`` of the
    declarations, Issue #5362: F17.210 for a current smoker, F10.20 for a heavy drinker), the metabolic enrichers'
    codes (BMI → E66.*, ``_*_CODE`` constants) and the obstetric-history
    Condition the FHIR emitter adds (``ctx.mapped("Z87.59")``). They reached
    JP output as ICD-10-CM-only codes (F17.210, F10.20, E66.3, G47.30, Z87.59)
    because no channel of this guard covered them."""
    sources = {
        "clinosim/modules/metabolic/engine.py": r'(?:_CODE = |return )"([A-Z][0-9][0-9A-Z.]*)"',
        "clinosim/modules/output/fhir_r4/conditions/conditions.py": r'ctx\.mapped\("([A-Z][0-9][0-9A-Z.]*)"\)',
    }
    codes: set[str] = set()
    declarations = os.path.join(ROOT, "clinosim/modules/clinical_course/reference_data/person_attributes/*.yaml")
    for path in sorted(glob.glob(declarations)):
        with open(path) as f:
            codes |= {derived["icd_code"] for derived in yaml.safe_load(f).get("derived_conditions") or []}
    for rel, pattern in sources.items():
        with open(os.path.join(ROOT, rel)) as f:
            codes |= set(re.findall(pattern, f.read()))
    return codes


def _perinatal_codes() -> set[str]:
    """Every diagnosis code of a delivery, abortion or newborn stay (9th
    emittable source, Issue #3010): the codes of ``perinatal.yaml`` (delivery
    discharge, pregnancy complications, newborn conditions) and those the
    perinatal simulator writes (abortion outcomes, newborn Z38.0). Checked
    for both countries (US since Issue #3327, which registered Z37.0)."""
    codes: set[str] = set()
    fp = os.path.join(ROOT, "clinosim/locale/shared/perinatal.yaml")

    def _walk(node: object) -> None:
        if isinstance(node, dict):
            for key, val in node.items():
                if "code" in key and isinstance(val, str) and _ICD_LIKE.match(val):
                    codes.add(val)
                else:
                    _walk(val)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    with open(fp) as f:
        _walk(yaml.safe_load(f) or {})
    # The outcome codes (Z37.0, O03.9, O04.5) are written by the population module (Issue #4005).
    for source in ("clinosim/simulator/perinatal.py", "clinosim/modules/population/_pregnancy.py"):
        with open(os.path.join(ROOT, source)) as f:
            codes |= set(re.findall(r'"([A-Z][0-9]{2}\.[0-9A-Z]+)"', f.read()))
    return codes


# A genuine WHO ICD-10 code is 3-4 chars: a letter, two digits, optionally one decimal digit.
# CM granularity (5-7 chars, 7th-char extensions, X placeholders) is NOT valid WHO.
_WHO_FORMAT = re.compile(r"^[A-Z][0-9]{2}(\.[0-9])?$")

CM = _codes("clinosim/codes/data/icd-10-cm.yaml")
WHO = _codes("clinosim/codes/data/icd-10.yaml")
US_MAP = _map("clinosim/locale/us/code_mapping_diagnosis.yaml")
JP_MAP = _map("clinosim/locale/jp/code_mapping_diagnosis.yaml")
INTERNAL = _emittable_internal_codes()
LIFESTYLE = _lifestyle_codes()
ONSET_SEQUELA = _chronic_onset_and_sequela_codes()
RULE_TABLES = _rule_table_codes()
_COUNTRY_AGNOSTIC = (
    INTERNAL
    | _engine_differential_codes()
    | _family_history_codes()
    | _perinatal_admission_codes()
    | LIFESTYLE
    | ONSET_SEQUELA
    | RULE_TABLES
)
_CHRONIC_FOLLOWUP = _chronic_followup_codes()
# chronic_followup only fires for chronic conditions the locale actually
# has, so intersect with the locale demographics rather than assert every
# followup key resolves in both locales (Issue #1035: C15/C16/C25/C67/C71
# are JP-only cancers not present in US demographics).
PERINATAL = _perinatal_codes()
US_EMITTABLE = (
    _COUNTRY_AGNOSTIC
    | _locale_chronic_codes("us")
    | (_CHRONIC_FOLLOWUP & _locale_chronic_codes("us"))
    | PERINATAL
    | _encounter_variant_codes("us")
    | _external_cause_codes("us")
)
JP_EMITTABLE = (
    _COUNTRY_AGNOSTIC
    | _locale_chronic_codes("jp")
    | (_CHRONIC_FOLLOWUP & _locale_chronic_codes("jp"))
    | PERINATAL
    | _encounter_variant_codes("jp")
    | _external_cause_codes("jp")
)


def _resolve_targets(mapping: dict, code: str) -> list[str]:
    """Return every possible mapped target for ``code``.

    A mapping entry is normally a string. Issue #957 introduced sex-
    conditional entries (currently only US C50) shaped as
    ``{default: <code>, by_sex: {F: <code>, M: <code>}}``; those expand
    to every string leaf inside the dict so the coverage sweep still
    finds them all.
    """
    value = mapping.get(code, code)
    if isinstance(value, dict):
        out: list[str] = []
        default = value.get("default")
        if isinstance(default, str):
            out.append(default)
        for leaf in (value.get("by_sex") or {}).values():
            if isinstance(leaf, str):
                out.append(leaf)
        return out or [code]
    return [str(value)]


def _all_map_targets(mapping: dict) -> list[str]:
    """Flatten every string leaf across the mapping (see ``_resolve_targets``)."""
    out: list[str] = []
    for value in mapping.values():
        if isinstance(value, dict):
            default = value.get("default")
            if isinstance(default, str):
                out.append(default)
            for leaf in (value.get("by_sex") or {}).values():
                if isinstance(leaf, str):
                    out.append(leaf)
        else:
            out.append(str(value))
    return out


def test_us_emittable_codes_resolve_billable_cm() -> None:
    missing = sorted(c for c in US_EMITTABLE if any(t not in CM for t in _resolve_targets(US_MAP, c)))
    assert not missing, (
        "Emittable diagnosis codes whose US target is not an exact key in icd-10-cm.yaml "
        f"(add the code or a code_mapping_diagnosis/US entry): {missing}"
    )


def test_every_us_emittable_code_is_in_the_bundled_cdc_file() -> None:
    """Issue #4959: a code written under ``http://hl7.org/fhir/sid/icd-10-cm`` exists in the CDC FY2027 order file.

    The enumeration is the most complete one the repository has: every internal code of ``US_EMITTABLE`` (the
    disease, encounter, differential, chronic, perinatal and other channels above) resolved through the US map, and
    every target of the map, all of which must also be keys of ``icd-10-cm.yaml``. The simulator's own WHO ICD-10
    codes (F00, J46, ...) that ICD-10-CM does not list therefore need an entry in the US map.
    """
    from clinosim.codes import icd10cm, upstream

    rows = upstream.table("icd10cm")
    emitted = {t for c in US_EMITTABLE for t in _resolve_targets(US_MAP, c)} | set(_all_map_targets(US_MAP)) | set(CM)
    missing = sorted(c for c in emitted if icd10cm.published_code(c) not in rows)
    assert not missing, f"ICD-10-CM codes the US output can emit that the bundled CDC file does not list: {missing}"


def test_jp_emittable_codes_resolve_true_who() -> None:
    missing = sorted(c for c in JP_EMITTABLE if any(t not in WHO for t in _resolve_targets(JP_MAP, c)))
    assert not missing, (
        "Emittable diagnosis codes whose JP target is not an exact WHO ICD-10 key in "
        f"icd-10.yaml (add the WHO code or a code_mapping_diagnosis/jp entry): {missing}"
    )


def test_diagnosis_map_targets_exist_in_code_data() -> None:
    bad_us = sorted(v for v in _all_map_targets(US_MAP) if v not in CM)
    bad_jp = sorted(v for v in _all_map_targets(JP_MAP) if v not in WHO)
    assert not bad_us, f"US code_mapping_diagnosis targets missing from icd-10-cm.yaml: {bad_us}"
    assert not bad_jp, f"JP code_mapping_diagnosis targets missing from icd-10.yaml (WHO): {bad_jp}"


def test_jp_never_emits_cm_granular_code() -> None:
    """JP Condition codes must be true WHO ICD-10 (3-4 char), never ICD-10-CM granularity
    (5-7 char, 7th-char extensions, X placeholders) emitted under the WHO system URI.
    Covers all three emittable sources: disease + encounter YAMLs + engine.py differentials."""
    cm_granular = sorted(c for c in JP_EMITTABLE if any(not _WHO_FORMAT.match(t) for t in _resolve_targets(JP_MAP, c)))
    assert not cm_granular, (
        "JP would emit non-WHO-format codes under the icd-10 (WHO) system URI; add a "
        f"code_mapping_diagnosis/jp entry folding each to its WHO 3-4 char code: {cm_granular}"
    )


def test_icd10_who_file_has_no_cm_granular_codes() -> None:
    """The WHO ICD-10 data file must not contain ICD-10-CM-granularity codes."""
    bad = sorted(c for c in WHO if not _WHO_FORMAT.match(c))
    assert not bad, f"icd-10.yaml (WHO) contains non-WHO-format (ICD-10-CM) codes: {bad}"


def test_hapi_absent_who_codes_are_remapped() -> None:
    """#284 regression: 3 WHO ICD-10 codes historically emitted by clinosim are
    absent from HAPI's ICD-10 CS (2019-covid-expanded, content=complete) and
    were remapped to HAPI-present equivalents. Pin the remap so a future
    accidental re-introduction is caught in CI.

    - I84 (Haemorrhoids) → K64.9 (WHO 2013+; I84 was retired)
    - R33.9 (Retention of urine, unspecified) → R33 (HAPI has no R33 subcodes)
    - S62.9 → S62.8 (HAPI attaches the "other/unspecified wrist/hand fracture"
      display to S62.8, not S62.9)
    """
    assert "I84" not in WHO, "I84 was retired from WHO ICD-10 2013+; use K64.9 (#284)"
    assert "R33.9" not in WHO, "HAPI ICD-10 CS has no R33 subcodes; use R33 (#284)"
    assert "S62.9" not in WHO, "HAPI ICD-10 CS attaches the display to S62.8 (#284)"
    assert "K64.9" in WHO, "K64.9 (unspecified haemorrhoids) required (#284)"
    assert "R33" in WHO, "R33 (Retention of urine) required (#284)"
    assert "S62.8" in WHO, "S62.8 (Fracture of other/unspecified wrist/hand) required (#284)"
    # JP code_mapping must fold CM/legacy codes to the HAPI-present WHO code.
    assert JP_MAP.get("R33.9") == "R33", "jp map R33.9 → R33 required (#284)"
    assert JP_MAP.get("S62.90XA") == "S62.8", "jp map S62.90XA → S62.8 required (#284)"


def test_lifestyle_channel_finds_the_python_written_codes() -> None:
    """The lifestyle channel must keep seeing the codes written from Python
    (a refactor that renames the pattern would silently empty it)."""
    assert {"F17.210", "F10.20", "E66.3", "E66.01", "E66.9", "G47.30", "K76.0", "E88.81", "Z87.59"} <= LIFESTYLE
    assert {"O03.9", "O04.5", "Z37.0", "Z38.0", "O24.9", "O42.9"} <= PERINATAL


def test_chronic_channels_see_the_codes_added_after_population_generation() -> None:
    """Issue #3327: G35 (demographics prevalence, onset event), I69.1 / I69.3
    (stroke sequela), the diabetic complications (onset events) and the rule
    tables were outside every channel, so they reached output unregistered."""
    assert {"G35", "I10", "E11.9"} <= _locale_chronic_codes("jp")
    assert {"G35", "I10", "E11.9"} <= _locale_chronic_codes("us")
    assert {"G35", "E11.21", "E11.311", "E11.42", "I69.1", "I69.3", "N18"} <= ONSET_SEQUELA
    assert {"R53.1", "R50.9", "R68.8", "T80.211A", "J95.851"} <= RULE_TABLES


@pytest.mark.needs_fetched("icd10-mhlw-ja", "icd10-who")
@pytest.mark.parametrize(
    ("code", "short_ja"),
    [
        ("G35", "多発性硬化症"),
        ("I69.1", "脳出血後遺症"),
        ("I69.3", "脳梗塞後遺症"),
    ],
)
def test_jp_chronic_codes_have_official_and_clinical_names(code: str, short_ja: str) -> None:
    """Issue #3327: WHO English title, MHLW Japanese name (基本分類表), both read from the owners' installed files,
    and a clinical short name for prose."""
    from clinosim.codes.icd10 import condition_label, icd10_display
    from tests.owner_names import mhlw_name, who_title

    assert icd10_display(code, "JP", "en") == who_title(code)
    assert icd10_display(code, "JP", "ja") == mhlw_name(code)
    assert condition_label(code, "JP", "ja") == short_ja
