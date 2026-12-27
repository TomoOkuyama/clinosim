"""Cohort summary: patient, condition and encounter statistics of a dataset.

``summary/cohort-summary.json`` sits next to ``cif/``, ``fhir_r4/`` and
``catalog/``. It is computed from the CIF records only (never from the FHIR
export), so every output has it, CIF-only runs included, and it is not part of
CIF: ``cif/metadata.json`` only points at it (``cohort_summary``).

The file is deterministic. It holds no timestamp, every mapping is written with
sorted keys and every list has an explicit order, so two runs on the same CIF
give identical bytes. The fields are specified in
``docs/reference/output-formats.md`` ("Cohort summary").

Rules the counts follow:

* A patient is counted once, whatever the number of CIF records (one file per
  encounter episode) the patient has.
* Age bands are the ``age_distribution`` bands of the country's
  ``locale/<c>/demographics.yaml``, applied to the age on the snapshot date
  (from the date of birth; the stored age when the date of birth is absent).
  An age above the last band falls in the last band.
* Chronic conditions are those of the patient's latest record (the record with
  the latest encounter start), as the FHIR Condition export maps them.
* Principal diagnoses are those of inpatient stays (discharge diagnosis, else
  admission diagnosis), mapped to the country's code system as the FHIR export
  emits them; a patient with several stays of one diagnosis counts once.
* Display names come from the code registry in the cohort's language, then
  English; a code with no registered display has ``display: null``.
"""

from __future__ import annotations

import glob
import json
import os
import statistics
from collections import Counter
from collections.abc import Iterable
from typing import Any

from clinosim.age_bands import age_in_years, find_age_band_or_last, parse_closed_age_band
from clinosim.codes import display as code_display
from clinosim.codes import get_system_uri, system_key_for
from clinosim.countries import lang_for
from clinosim.locale.loader import load_demographics, map_diagnosis_code
from clinosim.timeutil import parse_iso_datetime

SUMMARY_DIRNAME = "summary"
SUMMARY_FILENAME = "cohort-summary.json"
METADATA_KEY = "cohort_summary"
SCHEMA_VERSION = 1

# CIF encounter_type of a hospital stay and the discharge disposition of a death.
INPATIENT_TYPE = "inpatient"
DEATH_DISPOSITION = "exp"


def _date_part(value: Any) -> str:
    """``YYYY-MM-DD`` of an ISO date or datetime string, "" when absent."""
    return str(value)[:10] if value else ""


def _age_on(patient: dict[str, Any], snapshot: str) -> int | None:
    years = age_in_years(_date_part(patient.get("date_of_birth")), _date_part(snapshot))
    if years is not None:
        return years
    age = patient.get("age")
    return int(age) if isinstance(age, (int, float)) else None


def _first_start(record: dict[str, Any]) -> str:
    starts = [str(e.get("admission_datetime") or "") for e in record.get("encounters") or []]
    starts = [s for s in starts if s]
    return min(starts) if starts else ""


def _concept_rows(counts: dict[str, set[int]], system_uri: str, system_key: str, lang: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = [
        {
            "code": code,
            "system": system_uri,
            "display": code_display(system_key, code, lang),
            "patients": len(patients),
        }
        for code, patients in counts.items()
    ]
    rows.sort(key=lambda r: (-int(r["patients"]), str(r["code"])))
    return rows


def record_summary(record: dict[str, Any], *, country: str) -> tuple[str, dict[str, Any]]:
    """The patient id of one CIF record and what that record alone adds to the cohort summary.

    The patient id is ``""`` for a record that names none. :func:`merge_record_summaries` puts the records of a
    patient back together, so a run that regenerates only some of a patient's records keeps the rest from the ledger.
    """
    patient = record.get("patient") or {}
    pid = str(patient.get("patient_id") or "")
    item: dict[str, Any] = {
        "latest_start": "",
        "patient": None,
        "principal": [],
        "in_hospital_death": False,
        "encounter_types": {},
        "stays": 0,
        "stay_deaths": 0,
        "los_days": [],
    }
    if not pid:
        return "", item
    chronic_codes = [str(c.get("code") or "") for c in patient.get("chronic_conditions") or [] if isinstance(c, dict)]
    item["latest_start"] = _first_start(record)
    item["patient"] = {
        "sex": patient.get("sex"),
        "date_of_birth": patient.get("date_of_birth"),
        "age": patient.get("age"),
        "date_of_death": patient.get("date_of_death"),
        "chronic_codes": chronic_codes,
    }
    dx = record.get("clinical_diagnosis") or {}
    for enc in record.get("encounters") or []:
        etype = str(enc.get("encounter_type") or "unknown")
        item["encounter_types"][etype] = item["encounter_types"].get(etype, 0) + 1
        died = enc.get("discharge_disposition") == DEATH_DISPOSITION
        if died:
            item["in_hospital_death"] = True
        if etype != INPATIENT_TYPE:
            continue
        item["stays"] += 1
        item["stay_deaths"] += int(died)
        adm, dis = (
            parse_iso_datetime(enc.get("admission_datetime")),
            parse_iso_datetime(enc.get("discharge_datetime")),
        )
        if adm and dis and dis >= adm:
            item["los_days"].append((dis - adm).total_seconds() / 86400.0)
        raw = dx.get("discharge_diagnosis_code") or dx.get("admission_diagnosis_code") or ""
        if raw:
            code = map_diagnosis_code(raw, country, sex=str(patient.get("sex") or ""), chronic_codes=chronic_codes)
            if code not in item["principal"]:
                item["principal"].append(code)
    return pid, item


def merge_record_summaries(items: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """One patient's contribution, from the :func:`record_summary` of each of their records in record-key order.

    The patient block comes from the record that starts last, as a single pass over the records gives it; the counts
    add up and the principal diagnoses keep the order of their first record.
    """
    out: dict[str, Any] = {
        "latest_start": "",
        "patient": None,
        "principal": [],
        "in_hospital_death": False,
        "encounter_types": {},
        "stays": 0,
        "stay_deaths": 0,
        "los_days": [],
    }
    for item in items:
        if item["patient"] is None:
            continue
        if out["patient"] is None or item["latest_start"] >= out["latest_start"]:
            out["latest_start"] = item["latest_start"]
            out["patient"] = item["patient"]
        for etype, count in item["encounter_types"].items():
            out["encounter_types"][etype] = out["encounter_types"].get(etype, 0) + count
        out["in_hospital_death"] = out["in_hospital_death"] or item["in_hospital_death"]
        out["stays"] += item["stays"]
        out["stay_deaths"] += item["stay_deaths"]
        out["los_days"].extend(item["los_days"])
        for code in item["principal"]:
            if code not in out["principal"]:
                out["principal"].append(code)
    return out


def patient_summaries(records: Iterable[dict[str, Any]], *, country: str) -> dict[str, dict[str, Any]]:
    """What each patient adds to the cohort summary, by patient id, from the CIF record dicts ``records``.

    A contribution is JSON-serialisable and holds nothing that depends on the period or the snapshot, so it stays
    valid for as long as the patient's records do (:func:`combine_patient_summaries` applies those).
    """
    per_patient: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        pid, item = record_summary(record, country=country)
        if pid:
            per_patient.setdefault(pid, []).append(item)
    return {pid: merge_record_summaries(items) for pid, items in per_patient.items()}


def combine_patient_summaries(
    contributions: Iterable[dict[str, Any]],
    *,
    country: str,
    period_start: str | None,
    period_end: str | None,
    snapshot_date: str | None,
) -> dict[str, Any]:
    """The cohort summary of the patients whose ``contributions`` (:func:`patient_summaries`) are given."""
    lang = lang_for(country)
    snapshot = _date_part(snapshot_date) or _date_part(period_end)
    start, end = _date_part(period_start), _date_part(period_end) or snapshot
    bands = list(load_demographics(country).get("age_distribution", {}))
    bands.sort(key=lambda b: parse_closed_age_band(b)[0])

    total = 0
    by_sex: Counter[str] = Counter()
    by_band: Counter[str] = Counter()
    chronic: dict[str, set[int]] = {}
    principal: dict[str, set[int]] = {}
    deaths = 0
    in_hospital_deaths = 0
    encounter_types: Counter[str] = Counter()
    stays = 0
    los_days: list[float] = []
    stay_deaths = 0
    for number, item in enumerate(contributions):
        total += 1
        patient = item["patient"]
        by_sex[str(patient.get("sex") or "unknown")] += 1
        age = _age_on(patient, snapshot)
        if age is not None and bands:
            by_band[find_age_band_or_last(bands, max(age, 0))] += 1
        raw_codes = patient["chronic_codes"]
        for raw in raw_codes:
            if raw:
                code = map_diagnosis_code(raw, country, sex=str(patient.get("sex") or ""), chronic_codes=raw_codes)
                chronic.setdefault(code, set()).add(number)
        died_on = _date_part(patient.get("date_of_death"))
        if died_on and (not start or died_on >= start) and (not end or died_on <= end):
            deaths += 1
        for code in item["principal"]:
            principal.setdefault(code, set()).add(number)
        in_hospital_deaths += bool(item["in_hospital_death"])
        encounter_types.update(item["encounter_types"])
        stays += item["stays"]
        stay_deaths += item["stay_deaths"]
        los_days.extend(item["los_days"])

    dx_key = system_key_for("diagnosis", country)
    dx_uri = get_system_uri(dx_key)
    los = (
        {"mean": round(statistics.fmean(los_days), 2), "median": round(statistics.median(los_days), 2)}
        if los_days
        else {"mean": None, "median": None}
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "country": country,
        "language": lang,
        "period": {"start": start or None, "end": end or None},
        "snapshot_date": snapshot or None,
        "patients": {
            "total": total,
            "by_sex": dict(sorted(by_sex.items())),
            "by_age_band": [{"band": b, "patients": by_band.get(b, 0)} for b in bands],
            "deaths": {"total": deaths, "in_hospital": in_hospital_deaths},
        },
        "conditions": {
            "chronic": _concept_rows(chronic, dx_uri, dx_key, lang),
            "inpatient_principal_diagnosis": _concept_rows(principal, dx_uri, dx_key, lang),
        },
        "encounters": {
            "total": sum(encounter_types.values()),
            "by_type": dict(sorted(encounter_types.items())),
            "inpatient": {
                "stays": stays,
                "finished_stays": len(los_days),
                "length_of_stay_days": los,
                "in_hospital_deaths": stay_deaths,
            },
        },
    }


def build_cohort_summary(
    records: Iterable[dict[str, Any]],
    *,
    country: str,
    period_start: str | None,
    period_end: str | None,
    snapshot_date: str | None,
) -> dict[str, Any]:
    """Summary of the CIF record dicts ``records`` (see the module docstring)."""
    return combine_patient_summaries(
        patient_summaries(records, country=country).values(),
        country=country,
        period_start=period_start,
        period_end=period_end,
        snapshot_date=snapshot_date,
    )


def summary_path_for(cif_dir: str) -> str:
    """``summary/cohort-summary.json`` next to the ``cif/`` directory."""
    return os.path.join(os.path.dirname(os.path.abspath(cif_dir)), SUMMARY_DIRNAME, SUMMARY_FILENAME)


def _iter_cif_records(cif_dir: str) -> Iterable[dict[str, Any]]:
    for path in sorted(glob.glob(os.path.join(cif_dir, "structural", "patients", "*.json"))):
        with open(path, encoding="utf-8") as f:
            yield json.load(f)


def write_cohort_summary(cif_dir: str, contributions: Iterable[dict[str, Any]] | None = None) -> str:
    """Write ``summary/cohort-summary.json`` for the CIF in ``cif_dir`` and point
    ``cif/metadata.json`` at it (``cohort_summary``, relative to the dataset
    root). Returns the summary path.

    With ``contributions`` (:func:`patient_summaries` of the whole cohort) they are summarised instead of the records
    in ``cif_dir``, which then may hold only some of the patients.
    """
    meta_path = os.path.join(cif_dir, "metadata.json")
    with open(meta_path, encoding="utf-8") as f:
        meta = json.load(f)
    country = str(meta.get("country") or "")
    if contributions is None:
        contributions = patient_summaries(_iter_cif_records(cif_dir), country=country).values()
    summary = combine_patient_summaries(
        contributions,
        country=country,
        period_start=meta.get("simulation_period_start"),
        period_end=meta.get("simulation_period_end"),
        snapshot_date=meta.get("snapshot_date"),
    )
    path = summary_path_for(cif_dir)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, sort_keys=True, ensure_ascii=False)
        f.write("\n")
    root = os.path.dirname(os.path.abspath(cif_dir))
    meta[METADATA_KEY] = os.path.relpath(path, root).replace(os.sep, "/")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
    return path
