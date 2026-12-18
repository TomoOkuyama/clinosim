"""Pure FHIR reference-data dictionaries (code/SNOMED/region lookup tables).

FA-1 Phase 2: module-level data literals extracted verbatim from
fhir_r4_adapter.py. These are pure data (no functions, no dependencies on
other adapter symbols) and are re-exported by fhir_r4_adapter as a facade.
"""

from __future__ import annotations

from functools import cache

from clinosim.codes import display, get_system_uri
from clinosim.codes.snomed import snomed_rows

_SEVERITY_SNOMED: dict[str, dict[str, str]] = {}  # filled below from codes/data/snomed-maps.yaml

# iris4h-ai feedback F-4: JP Core `JP_ConditionSeverity_VS` は
# JP_ConditionSeverity_CS の 4 code(MI/MO/SE/UK)のみを許容。SNOMED は
# ValueSet 外 = ~5k info。JP output では JP CS を primary、SNOMED を
# secondary(国際互換性のため保持)として emit する。
#
# URI 出典:iris4h-ai/tx-server-build/.../CodeSystem-jp-condition-severity-cs.json
# (JP CS の display は `中度`、`中等度` ではないので注意)
_JP_CONDITION_SEVERITY_CS = get_system_uri("jp-condition-severity")


@cache
def severity_jp() -> dict[str, dict[str, str]]:
    """The JP Core condition-severity coding by clinosim severity, with the display read from the fetched package."""
    return {
        sev: {"code": code, "display": display("jp-condition-severity", code, "ja") or ""}
        for sev, code in (("mild", "MI"), ("moderate", "MO"), ("severe", "SE"))
    }


# NOTE: 過去に定義していた `_JP_OBSERVATION_REFERENCE_RANGE_SOURCE_URL`
# (`.../StructureDefinition/JP_Observation_ReferenceRangeSource`)は削除。
# 2026-07-17 fhir-jp-validator report で以下 2 点が判明したため:
# (1) URL は JP Core 1.2.0 / JP-CLINS 1.13.0 / jpfhir-terminology 2.2611.0
#     の StructureDefinition カタログに存在せず、HAPI が "extension is
#     unknown" として reject する。
# (2) `JP_Observation_LabResult_eCS` は `Observation.referenceRange.
#     extension max=0` を定めており、たとえ spec-valid URL でも emit 不可。
# → clinosim は referenceRangeSource extension を emit しない。
# 該当 issue: #202、削除の PR は fix/observation-reference-range-strip-extension。


# 47 prefecture → JIS X 0401 code mapping now lives in
# `clinosim/codes/data/jis-x-0401-prefectures.yaml` (post-#1880 review,
# hardcoded-audit Finding 4) — JIS X 0401 is a standards registry; the
# data belongs beside the other authority-adjacent catalogs. Load via
# `clinosim.codes.prefectures.prefecture_code()` (Issue #2265).


# Encounter type -> SNOMED code lives in
# clinosim/codes/data/snomed-maps.yaml (encounter_type) via
# clinosim.codes.snomed.snomed_for (Phase 3.β.4,
# #1808 follow-up). Displays resolve through
# `code_lookup("snomed-ct", …)` against the authority yaml; this
# module no longer carries any SNOMED code constants for encounter
# types.


_SEVERITY_SNOMED.update(snomed_rows("severity"))
