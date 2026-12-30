"""Writes ECG and coronary angiography reports. An ECG is read for rhythm, rate, axis, intervals and
ST-T changes and an angiogram for the culprit lesion, following the patient's disease and heart
rate instead of the generic radiology report text. It sets the text of cardiac reports in the
generated output.

An ECG is read for rhythm, rate, axis, intervals and ST-T changes, and a
coronary angiogram for the culprit lesion — not with the radiology impression
templates or the generic "no acute findings in the imaged field" report. The
content follows the patient's state: the stay's disease and ICD-10 code (the
acute-MI territory), a chronic atrial fibrillation diagnosis and the heart
rate recorded nearest the study. Data: ``reference_data/cardiac_reports.yaml``;
wording: ``cardiac_report.*`` in ``locale/shared/narrative_phrases.yaml``.
No RNG (the echo phenotype and LVEF come from SHA-seeded quantiles).

See Issue #3020.
"""

from __future__ import annotations

import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from clinosim import determinism
from clinosim.codes.snomed import load_snomed_map
from clinosim.datafiles import load_validated_yaml
from clinosim.locale.i18n import t
from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.types.imaging import RadiologyReport

_YAML = Path(__file__).resolve().parent / "reference_data" / "cardiac_reports.yaml"


class _Ecg(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sinus_bradycardia_below: int = Field(gt=0)
    sinus_tachycardia_above: int = Field(gt=0)
    atrial_fibrillation_diseases: list[str]
    atrial_fibrillation_codes: list[str]
    acute_mi_st_pattern: dict[str, str] = Field(min_length=1)


class _CoronaryAngiography(BaseModel):
    model_config = ConfigDict(extra="forbid")

    culprit_by_code: dict[str, str] = Field(min_length=1)
    lesion_by_vessel: dict[str, str] = Field(min_length=1)


class _Phenotype(BaseModel):
    model_config = ConfigDict(extra="forbid")

    weight: float = Field(gt=0)
    lvef: tuple[int, int]


class _Echocardiography(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diseases: dict[str, dict[str, _Phenotype]]


class CardiacReports(BaseModel):
    """Shape of ``cardiac_reports.yaml``."""

    model_config = ConfigDict(extra="forbid")

    # Issue #4501: the diseases whose stay is read as an acute MI (with an I21
    # stay code, whatever the disease).
    acute_mi_diseases: list[str] = Field(min_length=1)
    ecg: _Ecg
    coronary_angiography: _CoronaryAngiography
    echocardiography: _Echocardiography


@lru_cache(maxsize=1)
def _load_config() -> CardiacReports:
    return CardiacReports.model_validate(load_validated_yaml(_YAML, CardiacReports))


def _by_code(table: dict[str, str], code: str) -> str | None:
    """The entry whose key is the longest prefix of ``code``."""
    hits = [k for k in table if code.upper().startswith(k.upper())]
    return table[max(hits, key=len)] if hits else None


def _study_time(order: Any) -> datetime | None:
    when = _o(order, "ordered_datetime", None)
    return when if isinstance(when, datetime) else None


def _heart_rate(record: Any, when: datetime | None) -> int | None:
    """Heart rate of the vital-sign set recorded nearest the study."""
    rows = [
        (v, _o(v, "timestamp", None))
        for v in (_o(record, "vital_signs", []) or [])
        if _o(v, "heart_rate", None) is not None
    ]
    rows = [(v, ts) for v, ts in rows if isinstance(ts, datetime)]
    if not rows:
        return None
    if when is None:
        return int(_o(rows[0][0], "heart_rate", 0))
    best = min(rows, key=lambda r: abs((r[1] - when).total_seconds()))
    return int(_o(best[0], "heart_rate", 0))


def _day_of_stay(record: Any, when: datetime | None) -> int:
    encs = _o(record, "encounters", []) or []
    admit = _o(encs[0], "admission_datetime", None) if encs else None
    if not isinstance(admit, datetime) or when is None:
        return 0
    return max(0, (when.date() - admit.date()).days)


def _stay_code(record: Any) -> str:
    dx = _o(record, "clinical_diagnosis", None)
    return str(_o(dx, "admission_diagnosis_code", "") or _o(dx, "discharge_diagnosis_code", "") or "")


def _disease_id(record: Any) -> str:
    return str((_o(record, "extensions", {}) or {}).get("_disease_id", "") or _o(record, "disease_id", "") or "")


def _chronic_codes(record: Any) -> list[str]:
    patient = _o(record, "patient", None)
    return [str(_o(c, "code", "") or c) for c in (_o(patient, "chronic_conditions", []) or [])]


def _is_acute_mi(record: Any) -> bool:
    return _disease_id(record) in _load_config().acute_mi_diseases or _stay_code(record).upper().startswith("I21")


def _text(parts: list[tuple[str, dict[str, Any]]], lang: str) -> str:
    """Phrases joined as one sentence in ``lang``."""
    return t("list_sep.serial", lang).join(t(f"cardiac_report.{k}", lang, **kw) for k, kw in parts) + t(
        "list_sep.period", lang
    )


def _ecg_report(record: Any, order: Any, report_id: str) -> RadiologyReport:
    cfg = _load_config().ecg
    when = _study_time(order)
    hr = _heart_rate(record, when)
    af = _disease_id(record) in cfg.atrial_fibrillation_diseases or any(
        c.upper().startswith(tuple(cfg.atrial_fibrillation_codes)) for c in _chronic_codes(record)
    )
    if af:
        rhythm = "atrial_fibrillation"
    elif hr is not None and hr > cfg.sinus_tachycardia_above:
        rhythm = "sinus_tachycardia"
    elif hr is not None and hr < cfg.sinus_bradycardia_below:
        rhythm = "sinus_bradycardia"
    else:
        rhythm = "sinus"
    st = "none"
    impression = {
        "atrial_fibrillation": "atrial_fibrillation_rapid"
        if hr is not None and hr > cfg.sinus_tachycardia_above
        else "atrial_fibrillation",
        "sinus_tachycardia": "sinus_tachycardia",
        "sinus_bradycardia": "sinus_bradycardia",
        "sinus": "normal",
    }[rhythm]
    if _is_acute_mi(record):
        pattern = _by_code(cfg.acute_mi_st_pattern, _stay_code(record)) or "ischemic"
        # The admission ECG (and one ordered STAT on a later day for ongoing
        # ischemia) shows the acute pattern; later routine ECGs its evolution.
        acute = _day_of_stay(record, when) == 0 or "stat" in str(_o(order, "display_name", "") or "").lower()
        if acute:
            st, impression = pattern, pattern
        else:
            st = "evolving_elevation" if pattern.endswith("elevation") else "evolving"
            impression = "evolving"
    parts: list[tuple[str, dict[str, Any]]] = [(f"ecg_rhythm_{rhythm}", {})]
    if hr is not None:
        parts.append(("ecg_rate", {"hr": hr}))
    parts.append(("ecg_axis_normal", {}))
    parts.append(("ecg_intervals_normal_af" if af else "ecg_intervals_normal", {}))
    parts.append((f"ecg_st_{st}", {}))
    return RadiologyReport(
        report_id=report_id,
        status="final",
        findings_text=_text(parts, "en"),
        findings_text_ja=_text(parts, "ja"),
        impression_text=t(f"cardiac_report.ecg_impression_{impression}", "en"),
        impression_text_ja=t(f"cardiac_report.ecg_impression_{impression}", "ja"),
    )


def _angiography_phrases(record: Any) -> tuple[str, str]:
    """The finding and impression of the first angiogram of an acute MI stay, agreeing with the treatment of the
    stay (Issue #4699): the artery of a stent procedure, multivessel disease before a bypass, no lesion to
    revascularise for a stay treated with drugs only."""
    lesion = _by_code(_load_config().coronary_angiography.culprit_by_code, _stay_code(record)) or "lad"
    if _disease_id(record) not in _load_config().acute_mi_diseases:
        return f"cag_culprit_{lesion}", "cag_impression_culprit"
    procedures = _o(record, "procedures", []) or []
    types = {str(_o(p, "procedure_type", "")) for p in procedures}
    if "coronary_artery_bypass" in types:
        return "cag_multivessel", "cag_impression_multivessel"
    stent = next((p for p in procedures if _o(p, "procedure_type", "") == "coronary_pci"), None)
    if stent is None:
        return "cag_medical", "cag_impression_medical"
    vessel = str(_o(stent, "target_vessel", "") or "")
    named = {code: key for key, code in load_snomed_map("coronary_vessel").items()}.get(vessel, "")
    lesion = _load_config().coronary_angiography.lesion_by_vessel.get(named, lesion)
    return f"cag_culprit_{lesion}", "cag_impression_culprit"


def _coronary_angiography_report(record: Any, order: Any, report_id: str) -> RadiologyReport:
    if not _is_acute_mi(record):
        findings, impression = "cag_no_significant_stenosis", "cag_impression_no_significant_stenosis"
    elif "repeat" in str(_o(order, "display_name", "") or "").lower():
        findings, impression = "cag_residual", "cag_impression_residual"
    else:
        findings, impression = _angiography_phrases(record)
    return RadiologyReport(
        report_id=report_id,
        status="final",
        findings_text=t(f"cardiac_report.{findings}", "en"),
        findings_text_ja=t(f"cardiac_report.{findings}", "ja"),
        impression_text=t(f"cardiac_report.{impression}", "en"),
        impression_text_ja=t(f"cardiac_report.{impression}", "ja"),
    )


def _echo_report(record: Any, order: Any, report_id: str) -> RadiologyReport | None:
    """A transthoracic echo of a heart-failure stay (Issue #3451): the LVEF and
    the findings of the stay's phenotype, picked by SHA-seeded quantiles of the
    encounter id. ``None`` for a disease without an echo profile."""
    phenotypes = _load_config().echocardiography.diseases.get(_disease_id(record))
    name = str(_o(order, "display_name", "") or "").lower()
    if not phenotypes or "transesophageal" in name or re.search(r"\btee\b", name):
        return None
    enc = str(_o(order, "encounter_id", "") or "")
    kinds = tuple(phenotypes)
    kind = determinism.sha_weighted_choice(f"{enc}|echo_phenotype", kinds, tuple(phenotypes[k].weight for k in kinds))
    lo, hi = phenotypes[kind].lvef
    ef = lo + int(determinism.sha_quantile(f"{enc}|echo_lvef") * (hi - lo + 1))
    return RadiologyReport(
        report_id=report_id,
        status="final",
        findings_text=t(f"cardiac_report.echo_findings_{kind}", "en", ef=ef),
        findings_text_ja=t(f"cardiac_report.echo_findings_{kind}", "ja", ef=ef),
        impression_text=t(f"cardiac_report.echo_impression_{kind}", "en", ef=ef),
        impression_text_ja=t(f"cardiac_report.echo_impression_{kind}", "ja", ef=ef),
    )


def cardiac_report(
    modality: str, record: Any, order: Any, report_id: str, body_site_key: str = ""
) -> RadiologyReport | None:
    """The report of an ECG (modality ``ECG``), a coronary angiogram (``XA``) or
    the echocardiogram of a heart-failure stay (``US`` of the heart); ``None``
    for any other study, which keeps the radiology report."""
    if (modality, body_site_key) == ("US", "heart"):
        return _echo_report(record, order, report_id)
    if modality == "ECG":
        return _ecg_report(record, order, report_id)
    if modality == "XA":
        return _coronary_angiography_report(record, order, report_id)
    return None
