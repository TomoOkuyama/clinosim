"""Tests the FHIR family-history builder: one resource per relative, unique ids, Japanese relationship."""

import pytest

from clinosim.modules.output.fhir_r4.demographics.family_history import _bb_family_history
from clinosim.modules.output.fhir_r4.demographics.patient import resolve_patient_id
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.types.family_history import FamilyMemberHistoryRecord

pytestmark = pytest.mark.integration


def _ctx(country="US"):
    fams = [
        FamilyMemberHistoryRecord("MTH", "female", True, ["E11", "C50"]),
        FamilyMemberHistoryRecord("FTH", "male", False, ["I25"]),
    ]
    return BundleContext(
        record={"family_history": fams},
        country=country,
        roster_map={},
        hospital_config={},
        patient_data={},
        patient_id="pat-1",
        is_readmission=False,
        prior_encounter_id=None,
        primary_dx_code="",
        admit_dx_code="",
        admit_dx_system="icd-10-cm",
        primary_enc_id="enc-1",
        patient_sex="female",
    )


def test_builds_one_resource_per_relative():
    res = _bb_family_history(_ctx())
    assert len(res) == 2
    r0 = res[0]
    assert r0["resourceType"] == "FamilyMemberHistory"
    assert r0["status"] == "completed"
    assert r0["patient"] == {"reference": f"Patient/{resolve_patient_id('pat-1')}"}
    assert r0["relationship"]["coding"][0]["code"] == "MTH"
    assert r0["deceasedBoolean"] is True
    codes = [c["code"]["coding"][0]["code"] for c in r0["condition"]]
    # E11 (category header) folds to E11.9 (billable CM leaf) in US emission —
    # session 40 fix (FP-FH-CODE-RESOLUTION). Pre-fix output silently used the
    # child-fallback display ("with ketoacidosis without coma") which was
    # clinically wrong for a family-history-of-DM resource.
    assert "E11.9" in codes
    # PR #956 (#943 oncology): US ICD-10-CM adds `C50.919` (billable breast-CA
    # NOS leaf) — the category header `C50` folds to the leaf under the same
    # session-40 FP-FH-CODE-RESOLUTION mechanism as `E11 → E11.9`.
    assert any(c.startswith("C50") for c in codes)


def test_unique_ids():
    res = _bb_family_history(_ctx())
    ids = [r["id"] for r in res]
    assert len(ids) == len(set(ids))


def test_jp_localized_relationship():
    """Issue #360 G2 (2026-07-22): JP output emits English canonical on
    ``coding[].display`` (walker-safe on v3-RoleCode English-only CS) +
    Japanese on ``text`` (JP UI's source of truth). Pre-fix this test
    asserted JP on ``coding[].display``, but that display was
    subsequently stripped by
    ``_strip_japanese_display_on_english_only_systems`` — the fix moved
    the JP label into ``text``."""
    res = _bb_family_history(_ctx("JP"))
    rel = res[0]["relationship"]
    # Issue #369 revised (v23 regression fix): v3-RoleCode MTH canonical
    # ja display is "mother" (lowercase, NOT "natural mother"). See
    # family_history.yaml commentary — canonicals are per-code, not a
    # uniform pattern.
    assert rel["coding"][0]["display"] == "mother"
    assert rel["text"] == "母"
