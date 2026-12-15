"""Issue #332 — admit-source fallback code is authoritative.

Pins that:
1. `hl7-admit-source.yaml` no longer defines `hosp` (which is NOT in
   authoritative HL7 admit-source CS r4 7.2.0), and
2. `other` is defined instead (authoritative fallback for unspecified source),
3. the `fhir_r4/encounters/encounter.py` IMP hospitalization fallback emits `other`,
   not `hosp`.

authoritative HL7 admit-source concepts (r4 7.2.0):
hosp-trans/emd/outp/born/gp/mp/nursing/psych/rehab/other.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit


_REPO_ROOT = Path(__file__).resolve().parents[3]
_ADMIT_SOURCE_YAML = _REPO_ROOT / "clinosim" / "codes" / "data" / "hl7-admit-source.yaml"


def _load_codes() -> dict[str, dict[str, str]]:
    return yaml.safe_load(_ADMIT_SOURCE_YAML.read_text())["codes"]


def test_admit_source_yaml_removes_invalid_hosp_code() -> None:
    codes = _load_codes()
    assert "hosp" not in codes, (
        "Issue #332: 'hosp' は authoritative HL7 admit-source CS(r4 7.2.0)に無い。"
        "hl7-admit-source.yaml から削除済みであること。"
    )


def test_admit_source_yaml_has_authoritative_other_fallback() -> None:
    codes = _load_codes()
    assert "other" in codes, (
        "Issue #332: 'other' は IMP encounter admit_source 欠落時の "
        "semantic-honest な fallback として YAML に登録されていること。"
    )
    from clinosim.codes import tho

    assert tho.display("admit-source", "other") == "Other", "HL7's file gives 'other' its English display"
    assert codes["other"].get("ja"), "'other' must carry ja display"


def test_fhir_encounter_default_admit_source_code_is_other() -> None:
    """Issue #332 + Issue #941: IMP admit_source fallback code is "other"
    ("hosp" は authoritative CS 未収録で validation error 発火). Post-#941
    the constant lives in yaml
    (``clinosim/locale/shared/encounter_disposition_defaults.yaml``) rather
    than being hardcoded in the emitter, so validate the yaml AND check
    the runtime loader returns it."""
    from clinosim.locale.loader import load_encounter_disposition_defaults

    cfg = load_encounter_disposition_defaults()
    assert cfg["admit_source"]["fallback_code"] == "other", (
        "Issue #332: admit_source fallback は authoritative 'other' で emit すること"
    )
    assert cfg["admit_source"]["fallback_code"] != "hosp", "Issue #332: invalid 'hosp' 残存禁止。"
    # Emit path must route through the yaml loader, not hardcode. Any
    # residual raw `_default_code = "hosp"` in encounter.py is a
    # regression.
    src = (_REPO_ROOT / "clinosim" / "modules" / "output" / "fhir_r4" / "encounters" / "encounter.py").read_text()
    assert '_default_code = "hosp"' not in src, 'Issue #332: 従来の invalid `_default_code = "hosp"` は残存禁止。'
