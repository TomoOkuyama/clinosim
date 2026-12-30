"""``display_name`` → imaging-metadata inference (case D).

Call sites other than ``place_imaging_orders()`` (ED workflow, legacy
admission, ``treatment_mods``, ``unknown_condition`` path) populate
only ``Order.display_name`` and leave ``imaging_modality`` /
``imaging_body_site_code`` / ``imaging_views`` empty. To prevent those
orders from silent-dropping, this module infers canonical metadata
from ``display_name`` using a whitelist of regex patterns.

**Policy**:

- **Whitelist only — no guessing.** If no pattern matches, return
  ``None``; the enricher then emits a text-only stub, which preserves
  meaning better than a silent drop.
- **JP + EN both accepted** — real-world EHRs mix the two naming
  conventions.
- The ``body_site`` in the return value is a key from
  ``body_sites.yaml``; the ``modality`` is the DCM code from
  ``modalities.yaml`` (``CR`` / ``CT`` / ``MR`` / ``US`` / ``NM`` /
  ``PT`` / ``XA`` and so on).
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

from clinosim.datafiles import load_data_yaml
from clinosim.modules.imaging.engine import (
    SUPPORTED_BODY_SITES,
    SUPPORTED_MODALITIES,
    load_body_sites,
    load_modalities,
)

# Tuple layout: ``(regex, modality DCM code, body_site key, default views)``.
# ``body_site`` key is a key of ``body_sites.yaml`` (``chest`` / ``head``
# / ``abdomen`` / ...). ``views`` overrides
# ``modalities.yaml.default_views_by_body_site``. Separators accept
# space / hyphen / underscore (underscore because the inpatient +
# emergency simulator builds orders in the ``Chest_Xray_PA`` form).
_SEP = r"[\s\-_]*"  # Separator (any)
_PATTERNS: list[tuple[str, str, str, list[str]]] = [
    # ---- CR / plain X-ray ----
    # Issue #2699: the views decide the study — a portable AP film, PA and
    # lateral, or a single PA view; a plain "chest X-ray" takes the
    # modality's default views (PA + lateral).
    (rf"chest{_SEP}x{_SEP}?ray{_SEP}(?:portable|ap)\b", "CR", "chest", ["AP"]),
    (rf"chest{_SEP}x{_SEP}?ray{_SEP}pa{_SEP}(?:and{_SEP})?lateral", "CR", "chest", ["PA", "Lateral"]),
    (rf"chest{_SEP}x{_SEP}?ray{_SEP}pa\b", "CR", "chest", ["PA"]),
    (rf"chest{_SEP}x{_SEP}?ray|chest{_SEP}film|chest{_SEP}cr|cxr", "CR", "chest", []),
    (
        rf"胸部{_SEP}x[\s\-_]*(?:線|ray|p)|胸部{_SEP}単純{_SEP}(?:x{_SEP}(?:線|ray|p)|レ|レントゲン)|胸写|胸{_SEP}x{_SEP}p",
        "CR",
        "chest",
        ["PA"],
    ),
    (
        rf"abdomen{_SEP}x{_SEP}?ray|abdominal{_SEP}x{_SEP}?ray|kub|abd{_SEP}x{_SEP}?ray|xray{_SEP}abdomen",
        "CR",
        "abdomen",
        ["AP"],
    ),
    (rf"腹部{_SEP}x{_SEP}(?:線|ray|p)|腹部{_SEP}単純{_SEP}(?:x|レ)", "CR", "abdomen", ["AP"]),
    (rf"hand{_SEP}x{_SEP}?ray|hand{_SEP}film", "CR", "hand", ["PA"]),
    (rf"手{_SEP}(?:関節)?{_SEP}x{_SEP}(?:線|p)", "CR", "hand", ["PA"]),
    (rf"wrist{_SEP}x{_SEP}?ray(?:{_SEP}ap)?(?:{_SEP}lateral)?", "CR", "wrist", ["AP"]),
    (rf"手関節{_SEP}x{_SEP}(?:線|p)", "CR", "wrist", ["AP"]),
    (rf"hip{_SEP}x{_SEP}?ray", "CR", "hip", ["AP"]),
    (rf"股関節{_SEP}x{_SEP}(?:線|p)", "CR", "hip", ["AP"]),
    (rf"leg{_SEP}x{_SEP}?ray|lower{_SEP}extremity{_SEP}x{_SEP}?ray", "CR", "leg", ["AP"]),
    (rf"下肢{_SEP}x{_SEP}(?:線|p)", "CR", "leg", ["AP"]),
    # Issue #2655: ankle, foot and shoulder have their own body sites (views
    # from modalities.yaml). Knee stays folded into ``leg`` here.
    (rf"ankle{_SEP}x{_SEP}?ray", "CR", "ankle", []),
    (rf"foot{_SEP}x{_SEP}?ray", "CR", "foot", []),
    (rf"knee{_SEP}x{_SEP}?ray", "CR", "leg", ["AP"]),
    (
        rf"shoulder{_SEP}x{_SEP}?ray(?:{_SEP}ap)?(?:{_SEP}lateral)?(?:{_SEP}post{_SEP}reduction)?",
        "CR",
        "shoulder",
        [],
    ),
    # Issue #2657: a spine study names its region. An unspecified "spine
    # X-ray" is read as lumbar (the thoracolumbar compression-fracture and
    # back-pain work-ups that order it); a thoracic film stays vertebral column.
    (rf"cervical{_SEP}(?:spine{_SEP})?x{_SEP}?ray|c{_SEP}spine{_SEP}x{_SEP}?ray", "CR", "cervical_spine", []),
    (rf"thoracic{_SEP}(?:spine{_SEP})?x{_SEP}?ray", "CR", "spine", ["AP"]),
    (rf"spine{_SEP}x{_SEP}?ray|lumbar{_SEP}(?:spine{_SEP})?x{_SEP}?ray", "CR", "lumbar_spine", []),
    (rf"脊椎{_SEP}x{_SEP}(?:線|p)|(?:腰椎|頸椎|胸椎){_SEP}x{_SEP}(?:線|p)", "CR", "spine", ["AP"]),
    # ---- CT ----
    (rf"(?:head|brain|cranial){_SEP}ct|ct{_SEP}(?:head|brain)(?:{_SEP}noncontrast|{_SEP}stat)?", "CT", "head", []),
    (rf"頭部{_SEP}ct|脳{_SEP}ct", "CT", "head", []),
    (rf"(?:chest|thoracic){_SEP}ct|ct{_SEP}(?:chest|thorax)", "CT", "chest", []),
    (rf"胸部{_SEP}ct", "CT", "chest", []),
    # Issue #2654: abdomen + pelvis is its own study (not an abdomen-only CT).
    (rf"ct{_SEP}(?:abdomen|abd){_SEP}(?:and{_SEP}|/{_SEP})?pelvis", "CT", "abdomen_pelvis", []),
    (
        rf"abdominal?{_SEP}ct|ct{_SEP}(?:abdomen|abd)(?:{_SEP}(?:with|no)n?{_SEP}?contrast)?",
        "CT",
        "abdomen",
        [],
    ),
    (rf"腹部{_SEP}ct", "CT", "abdomen", []),
    (rf"(?:kidney|renal){_SEP}ct", "CT", "kidney", []),
    (rf"腎{_SEP}ct|腎臓{_SEP}ct", "CT", "kidney", []),
    # CT angiography — head/neck に routed
    (rf"ct{_SEP}angiography{_SEP}head{_SEP}neck", "CT", "head", ["angiography"]),
    # Soft-tissue CT with/without contrast (cellulitis / abscess /
    # tissue-injury workup). Folded into ``leg`` for the same
    # anatomic-most-common reason as Soft_tissue_ultrasound above.
    (
        rf"(?:ct{_SEP}soft{_SEP}tissue|soft{_SEP}tissue{_SEP}ct)(?:{_SEP}(?:with|no)n?{_SEP}?contrast)?|軟部{_SEP}ct",
        "CT",
        "leg",
        [],
    ),
    # ---- MR / MRA ----
    (rf"(?:head|brain|cranial){_SEP}mri|mri{_SEP}(?:head|brain)(?:{_SEP}dwi)?", "MR", "head", []),
    (rf"mra{_SEP}intracranial", "MR", "head", ["angiography"]),
    (rf"頭部{_SEP}mri|脳{_SEP}mri", "MR", "head", []),
    # Issue #2657: a spine or lumbar MRI images the lumbar spine.
    (rf"spine{_SEP}mri|lumbar{_SEP}mri|mri{_SEP}(?:spine|lumbar)", "MR", "lumbar_spine", []),
    (rf"(?:cervical|thoracic){_SEP}mri|mri{_SEP}(?:cervical|thoracic)", "MR", "spine", []),
    (rf"脊椎{_SEP}mri|(?:腰椎|頸椎|胸椎){_SEP}mri", "MR", "spine", []),
    (rf"abdominal?{_SEP}mri|mri{_SEP}abdomen", "MR", "abdomen", []),
    (rf"腹部{_SEP}mri", "MR", "abdomen", []),
    # ---- US ----
    (rf"abdominal?{_SEP}(?:ultrasound|us|sono)|abdomen{_SEP}sono", "US", "abdomen", []),
    (rf"腹部{_SEP}(?:超音波|エコー|us)", "US", "abdomen", []),
    (rf"(?:kidney|renal){_SEP}(?:ultrasound|us)", "US", "kidney", []),
    (rf"腎{_SEP}(?:超音波|エコー|us)", "US", "kidney", []),
    # Issue #2655: carotid duplex images the carotid arteries, an
    # echocardiogram (TTE) the heart; a bladder scan the urinary bladder.
    (rf"carotid{_SEP}(?:ultrasound|us)", "US", "carotid_artery", []),
    (rf"echocardiog(?:ram|raphy)(?:{_SEP}(?:tte|complete|bedside))?", "US", "heart", []),
    (rf"bladder{_SEP}(?:ultrasound|us|scan)", "US", "urinary_bladder", []),
    # MRCP: MR cholangiopancreatography of the biliary tract.
    (rf"mrcp|mr{_SEP}cholangio", "MR", "biliary_tract", []),
    # Lower-extremity venous US (DVT workup); ``US`` + ``leg`` has
    # Doppler views registered.
    (
        rf"lower{_SEP}extremity{_SEP}venous{_SEP}(?:ultrasound|us)|下肢{_SEP}静脈{_SEP}(?:超音波|エコー)",
        "US",
        "leg",
        [],
    ),
    # Soft-tissue US (cellulitis / abscess workup). Folded into ``leg``
    # because that is the anatomic site most common cellulitis targets;
    # no dedicated ``soft_tissue`` body_site exists in body_sites.yaml
    # (same fold-into-nearest-anatomy pattern as carotid → spine and
    # echo → chest above).
    (rf"soft{_SEP}tissue{_SEP}(?:ultrasound|us)|軟部{_SEP}(?:超音波|エコー|us)", "US", "leg", []),
    # ---- XA / angiography ----
    # Coronary angiography → XA of the coronary arteries (Issue #2655).
    (rf"coronary{_SEP}angio(?:graphy|gram)|冠動脈{_SEP}造影", "XA", "coronary_artery", []),
    # ---- MG ----
    # Issue #2870: a (bilateral, screening) mammogram.
    (rf"(?:bilateral{_SEP})?mammogra(?:m|phy)", "MG", "breast", []),
    # ---- ECG ----
    # Electrocardiogram orders that the ED / cardiac workup places via
    # ``OrderType.IMAGING``. DICOM waveform modality ``ECG``; the
    # body_site is folded into ``chest`` (same precision as echo). The
    # anchored regex form matches any display_name that starts with
    # ``ecg`` or ``ekg`` (e.g. ``ECG`` / ``ECG_12lead`` /
    # ``ECG_12lead_stat``) because ``\b`` does not treat ``_`` as a
    # boundary.
    (r"^(?:ecg|ekg)(?:[\s\-_].*)?$|心電図", "ECG", "chest", []),
]


class _RegionStudy(BaseModel):
    """One study of ``exam_region_patterns.yaml`` (Issue #3113)."""

    model_config = ConfigDict(extra="forbid")

    modality: str
    body_site: str
    views: list[str] = Field(default_factory=list)
    patterns: dict[str, list[str]] = Field(min_length=1)

    @field_validator("modality")
    @classmethod
    def _modality(cls, value: str) -> str:
        if value not in SUPPORTED_MODALITIES:
            raise ValueError(f"exam_region_patterns.yaml: unsupported modality {value!r}")
        return value

    @field_validator("body_site")
    @classmethod
    def _body_site(cls, value: str) -> str:
        if value not in SUPPORTED_BODY_SITES:
            raise ValueError(f"exam_region_patterns.yaml: unsupported body site {value!r}")
        return value


class _RegionStudies(BaseModel):
    """Shape of ``exam_region_patterns.yaml``."""

    model_config = ConfigDict(extra="forbid")

    studies: list[_RegionStudy] = Field(min_length=1)


_REGION_PATTERNS_YAML = Path(__file__).resolve().parent / "reference_data" / "exam_region_patterns.yaml"


@cache
def _load_region_patterns() -> tuple[tuple[str, str, str, list[str]], ...]:
    """The region- and indication-specific studies of
    ``reference_data/exam_region_patterns.yaml`` (Issue #3113), in the
    ``_PATTERNS`` tuple layout: every language's patterns joined into one
    alternation, ``{SEP}`` expanded to the separator class. Each pattern
    must compile."""
    raw = {k: v for k, v in (load_data_yaml(_REGION_PATTERNS_YAML) or {}).items() if k != "metadata"}
    out = []
    for study in _RegionStudies.model_validate(raw).studies:
        alternatives = [p.replace("{SEP}", _SEP) for lang in sorted(study.patterns) for p in study.patterns[lang]]
        pattern = "|".join(alternatives)
        re.compile(pattern)
        out.append((pattern, study.modality, study.body_site, list(study.views)))
    return tuple(out)


def infer_imaging_metadata(display_name: str) -> dict | None:
    """Infer ``(modality, body_site_snomed, views)`` from ``display_name``.

    Returns ``None`` when no whitelist entry matches, in which case the
    caller emits a text-only stub instead.

    Returns:
        A dict of the shape
        ``{"modality": str, "body_site_snomed": str, "views": list[str]}``,
        or ``None``. An empty string / empty list in one of the keys
        indicates a partial match; the caller decides what to do with
        it.
    """
    if not display_name:
        return None
    txt = display_name.strip().lower()
    body_sites = load_body_sites()
    modalities = load_modalities()

    # Issue #3113: region- / indication-specific studies first, so a generic
    # CT / US pattern does not claim them.
    for pattern, modality, body_key, views in (*_load_region_patterns(), *_PATTERNS):
        if re.search(pattern, txt, flags=re.IGNORECASE):
            bs = body_sites.get(body_key)
            if not bs:
                continue  # Key missing from body_sites.yaml — should have failed at load-time validation.
            snomed = bs.get("snomed", "")
            if not snomed:
                continue
            # Fall back to the modality's default views when none supplied.
            if not views:
                default_views = (
                    (modalities.get(modality, {}) or {}).get("default_views_by_body_site", {}).get(body_key, [])
                )
                views = list(default_views)
            return {
                "modality": modality,
                "body_site_snomed": snomed,
                "body_site_key": body_key,
                "views": list(views),
                "contrast": _is_ordered_with_contrast(txt),
            }
    return None


# Issue #2654: "contrast" in the (English, protocol) order name, but not a
# non-contrast order ("noncontrast", "non-contrast", "without contrast", "wo contrast").
_NO_CONTRAST = re.compile(rf"non{_SEP}contrast|without{_SEP}contrast|\bwo{_SEP}contrast")
_CONTRAST = re.compile(r"contrast")


def _is_ordered_with_contrast(txt: str) -> bool:
    """True when the order name asks for a contrast study."""
    return bool(_CONTRAST.search(txt)) and not _NO_CONTRAST.search(txt)
