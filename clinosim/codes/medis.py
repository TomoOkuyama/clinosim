"""Looks up the MEDIS disease management number (a Japanese standard disease master key) for an ICD-10
diagnosis code. It affects the Japanese disease coding in the generated FHIR output.

The verified seed crosswalk ICD-10 → MEDIS 病名管理番号 (codes only) lives in
``codes/data/icd10-medis-disease-keyno.yaml``; the disease name is read from the fetched
jpfhir-terminology package. ``clinosim.codes.icd10`` re-exports
``medis_disease_keyno`` for existing callers.

See Issue #2463.
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path

from clinosim.codes.loader import display
from clinosim.datafiles import load_data_yaml

__all__ = ["medis_disease_keyno"]

_ICD10_MHLW_FORM = re.compile(r"^[A-Z][0-9]{2}[0-9A-Z†*]+$")  # I509, E112†: no decimal point
_MEDIS_CROSSWALK = Path(__file__).parent / "data" / "icd10-medis-disease-keyno.yaml"


@cache
def _load_medis_crosswalk() -> dict[str, str]:
    if not _MEDIS_CROSSWALK.exists():
        return {}
    data = load_data_yaml(_MEDIS_CROSSWALK)
    return {str(icd).strip(): str(code).strip() for icd, code in (data.get("crosswalk") or {}).items() if code}


@cache
def _crosswalk_by_mhlw_form() -> dict[str, str]:
    """The crosswalk keyed by the form Japanese output writes the ICD-10 code in (``I509``, ``E112†``; Issue #4994)."""
    from clinosim.locale.icd10_form import mhlw_icd10_code

    return {mhlw_icd10_code(icd): code for icd, code in _load_medis_crosswalk().items()}


def medis_disease_keyno(icd_code: str) -> tuple[str, str] | None:
    """MEDIS 標準病名マスター 病名管理番号 ``(code, display)`` for an ICD-10 code:
    the exact code (in the WHO form ``I50.9`` or the MHLW form ``I509`` that Japanese output writes), then its
    3-character category; ``None`` when the
    verified seed crosswalk has no entry or the package lacks the code (Issue #1277)."""
    if not icd_code:
        return None
    crosswalk = _load_medis_crosswalk()
    code = crosswalk.get(icd_code) or _crosswalk_by_mhlw_form().get(icd_code)
    if code is None and "." in icd_code:
        code = crosswalk.get(icd_code.split(".")[0])
    if code is None and _ICD10_MHLW_FORM.match(icd_code):
        code = crosswalk.get(icd_code[:3])
    if code is None:
        return None
    name = display("medis-disease-keyno", code, "ja")  # fetched jpfhir-terminology package
    return (code, name) if name else None
