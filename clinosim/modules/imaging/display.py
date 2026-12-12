"""Gives the display name of an imaging exam in the output language, mapping the English LOINC long
name or LOINC code of a procedure to the registry display and then falling back to the imaging-exam
table. It sets exam names in the FHIR and narrative output.

Imaging exam display names, used by FHIR and narrative (Issues #2268, #3399).

A structured imaging order stores the English LOINC long name of its procedure
as its display name, so the exam display first maps an English LOINC long name
(or an imaging LOINC code) of a ``body_sites.yaml`` procedure to the registry
display in the target language, then falls back to the imaging-exam table of
``locale`` (``narrative_imaging.yaml``). The index lives here because
``body_sites.yaml`` is this module's reference data; the foundation package
``locale`` reads no module's data (Issue #4139).
"""

from __future__ import annotations

from functools import lru_cache

from clinosim.codes import display
from clinosim.locale.loader import imaging_exam_table_display
from clinosim.modules.imaging.engine import load_body_sites


def _norm_exam_name(name: str) -> str:
    return " ".join(str(name or "").lower().split())


@lru_cache(maxsize=1)
def imaging_loinc_by_english_name() -> dict[str, str]:
    """Normalised English LOINC long name -> LOINC code for every imaging
    procedure code of ``body_sites.yaml`` (Issue #3399); the first procedure in
    file order wins a shared name."""
    index: dict[str, str] = {}
    for site in load_body_sites().values():
        for proc in ((site or {}).get("procedure_codes") or {}).values():
            code = str((proc or {}).get("loinc") or "")
            name = _norm_exam_name(display("loinc", code, "en") or "")
            if code and name:
                index.setdefault(name, code)
    return index


def _imaging_loinc_codes() -> frozenset[str]:
    return frozenset(imaging_loinc_by_english_name().values())


def imaging_exam_display(exam_id: str, lang: str) -> str:
    """Display name of an imaging exam in ``lang``.

    An English LOINC long name or an imaging LOINC code resolves to the
    registry display in ``lang`` when that is a real translation (Issue #3399);
    anything else reads the imaging-exam table
    (``clinosim.locale.loader.imaging_exam_table_display``: case- and
    whitespace-insensitive keys, English fallback, an unknown exam humanised).
    """
    if not " ".join(str(exam_id or "").split()):
        return ""
    code = imaging_loinc_by_english_name().get(_norm_exam_name(exam_id))
    if code is None and str(exam_id).strip() in _imaging_loinc_codes():
        code = str(exam_id).strip()
    if code:
        localized = display("loinc", code, lang)
        if localized and localized != display("loinc", code, "en"):
            return localized
    return imaging_exam_table_display(str(exam_id), lang)
