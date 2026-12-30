"""Clinosim's own Japanese wording for the laboratory tests, measurements, documents and screening items it
emits, keyed by clinosim's own concept key. It affects the ``text`` of coded concepts and the wording of
narratives in Japanese output; it never changes a code or an English display.

The LOINC licence requires a notice to Regenstrief before any LOINC content is translated, so no Japanese text
is stored in the LOINC registry (``data/loinc.yaml`` is English only). The Japanese here is clinosim's own
wording of its own concept (``data/clinosim-observation-label.yaml``: concept key -> LOINC code it is coded
with, and the wording). It is not a translation of a LOINC name and is never shown as a LOINC display.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

from clinosim.countries import normalize_lang
from clinosim.datafiles import load_data_yaml

_PATH = Path(__file__).parent / "data" / "clinosim-observation-label.yaml"


@cache
def _load_labels_by_code() -> dict[str, dict[str, str]]:
    """``{LOINC code: {lang: wording}}`` built from the concept table (first concept per code wins)."""
    out: dict[str, dict[str, str]] = {}
    for concept in (load_data_yaml(_PATH).get("concepts") or {}).values():
        code = str(concept.get("loinc", ""))
        langs = {k: str(v) for k, v in concept.items() if k != "loinc" and isinstance(v, str)}
        out.setdefault(code, langs)
    return out


def concept_label(loinc_code: str, lang: str) -> str | None:
    """Clinosim's wording, in ``lang``, of the concept coded with ``loinc_code``; ``None`` when the concept has
    none in that language (the caller then shows the English LOINC display)."""
    return _load_labels_by_code().get(loinc_code, {}).get(normalize_lang(lang))
