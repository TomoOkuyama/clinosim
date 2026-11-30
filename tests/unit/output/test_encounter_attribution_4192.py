"""The encounter attribution index of a FHIR bundle (Issue #4192).

``EncounterAttribution`` holds, once per record, what the ED routing decides
with: the inpatient encounter of a stay admitted through the ED, its bridge
encounter, the ED window and the stay's ED physician. ``encounter_for``
answers which encounter a resource the builders would attach to the inpatient
encounter is on; the builders ask it (Issues #4193, #4234), and
``tests/unit/output/test_builder_encounter_attribution_4193.py`` checks the
rule over forced via-ED stays.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.ed_reattribution import (
    ED_DOC_TYPE_LOINC,
    EncounterAttribution,
    attributed_encounter_id,
    encounter_attribution,
)

pytestmark = pytest.mark.unit

_IMAGING_REPORT_LOINC = "18748-4"
_ADM = "2026-03-24T12:00:00"


_VIA_ED = {"encounters": [{"encounter_id": "ENC-1", "admit_source": "emd", "admission_datetime": _ADM}]}
_NOT_VIA_ED = {"encounters": [{"encounter_id": "ENC-1", "admit_source": "outp", "admission_datetime": _ADM}]}


def test_attribution_of_a_via_ed_stay():
    att = EncounterAttribution.of_record(_VIA_ED)
    assert (att.primary_id, att.imp_id, att.bridge_id) == ("ENC-1", "ENC-1", "ENC-1-ED")
    assert att.ed_window is not None and att.ed_window[1] == datetime(2026, 3, 24, 12, 0)
    in_ed = att.ed_window[0]
    assert att.encounter_for("Observation", in_ed, None) == "ENC-1-ED"
    assert att.encounter_for("Observation", att.ed_window[1], None) == "ENC-1"  # half-open window
    assert att.encounter_for("Observation", None, None) == "ENC-1"
    assert att.encounter_for("Composition", in_ed, _IMAGING_REPORT_LOINC) == "ENC-1-ED"
    assert att.encounter_for("Composition", in_ed, "11506-3") == "ENC-1"  # other documents stay type-routed
    for code in ED_DOC_TYPE_LOINC:
        assert att.encounter_for("DocumentReference", None, code) == "ENC-1-ED"
    assert att.encounter_for("Condition", in_ed, None) == "ENC-1"


def test_attribution_of_a_stay_not_via_ed():
    att = EncounterAttribution.of_record(_NOT_VIA_ED)
    assert (att.primary_id, att.imp_id, att.bridge_id, att.ed_window) == ("ENC-1", None, None, None)
    assert att.encounter_for("DocumentReference", None, next(iter(ED_DOC_TYPE_LOINC))) == "ENC-1"
    assert EncounterAttribution.of_record({"encounters": []}).primary_id == ""


def _ctx(attribution: EncounterAttribution | None = None) -> BundleContext:
    return BundleContext(
        record=_VIA_ED,
        country="US",
        roster_map={},
        hospital_config={},
        patient_data={},
        patient_id="P",
        is_readmission=False,
        prior_encounter_id=None,
        primary_dx_code="",
        admit_dx_code="",
        admit_dx_system="",
        primary_enc_id="ENC-1",
        patient_sex="",
        encounter_attribution=attribution,
    )


def test_the_builders_read_the_attribution_on_the_context():
    """A context whose attribution says "not via ED" is not routed even if its record is."""
    ctx = _ctx(EncounterAttribution.of_record(_NOT_VIA_ED))
    att = encounter_attribution(ctx)
    assert att is ctx.encounter_attribution
    assert attributed_encounter_id(att, "ENC-1", "Observation", "2026-03-24T11:59:00") == "ENC-1"
    assert not hasattr(ctx, "_ed_imp_id_cache") and not hasattr(ctx, "_ed_window_cache")


def test_the_attribution_is_built_on_first_use():
    ctx = _ctx()
    att = encounter_attribution(ctx)
    assert isinstance(ctx.encounter_attribution, EncounterAttribution) and att is ctx.encounter_attribution
    assert attributed_encounter_id(att, "ENC-1", "Observation", "2026-03-24T11:59:00") == "ENC-1-ED"
