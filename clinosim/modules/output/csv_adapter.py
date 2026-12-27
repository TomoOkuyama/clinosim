"""CSV adapter — Stage 3: convert CIF structural data to flat CSV files."""

from __future__ import annotations

import csv
import os
from collections.abc import Collection

from clinosim.age_bands import age_on_or_stored
from clinosim.codes import display, get_system_uri, lookup, system_key_for
from clinosim.countries import lang_for
from clinosim.locale.loaders.demographics import map_diagnosis_code
from clinosim.locale.snomed_policy import snomed_text
from clinosim.modules._shared import get_attr_or_key
from clinosim.modules.clinical_course.complications import complication_names as _complication_names_from_cif
from clinosim.modules.output.cif_reader import CIFReader
from clinosim.modules.output.fhir_r4.labs.microbiology import (
    resolve_culture_code,
    resolve_susceptibility_code,
)


def _record_start(record: dict) -> str:
    """The earliest ``admission_datetime`` of the record's encounters, "" when it has none."""
    starts = [str(e.get("admission_datetime") or "") for e in record.get("encounters") or []]
    return min((s for s in starts if s), default="")


def convert_cif_to_csv(
    cif_dir: str,
    output_dir: str,
    country: str,
    narrative_version: str = "current",
    patients: Collection[str] | None = None,
    records: Collection[str] | None = None,
) -> None:
    """Read CIF structural data and write flat CSV files.

    `country` selects the display language for resolved code names (US -> en, JP -> ja);
    CIF stores codes only, so diagnosis names are resolved here via clinosim.codes (AD-30).

    Uses CIFReader (AD-65 Task 4) for consistency with the FHIR adapter, even
    though the CSV tables emitted here do not currently include narrative
    content — a future documents.csv export would otherwise need a second,
    inconsistent load path.

    With ``patients`` the tables hold the rows of those patients' records only, and with ``records`` the rows of
    those record keys only (what a resume regenerates, Issue #5275).
    """
    # The same definition of a record's earliest contact as the FHIR path uses for a patient-level fact (#5281).
    from clinosim.modules.output.fhir_r4.conditions.conditions import record_first_start

    os.makedirs(output_dir, exist_ok=True)

    reader = CIFReader(cif_dir, narrative_version=narrative_version, patients=patients, records=records)

    patients_rows: list[dict] = []
    encounters_rows: list[dict] = []
    diagnoses_rows: list[dict] = []
    labs_rows: list[dict] = []
    vitals_rows: list[dict] = []
    orders_rows: list[dict] = []
    mar_rows: list[dict] = []
    proc_rows: list[dict] = []
    rehab_rows: list[dict] = []
    io_rows: list[dict] = []
    adl_rows: list[dict] = []
    nursing_rows: list[dict] = []
    rx_rows: list[dict] = []
    microbiology_rows: list[dict] = []
    imm_rows: list[dict] = []
    fh_rows: list[dict] = []
    # The family history belongs to the patient, not to one visit, so it is written once, at the earliest contact of
    # that patient: which record carries the rows must not depend on which records the export holds (Issue #5286).
    # Per patient: the start of the record the rows are held for, its key, and the rows themselves.
    family_history: dict[str, tuple[str, str, list[dict]]] = {}
    # With a subset of the records (Issue #5275) the record that holds the rows is found over every record of the
    # patient, so that the rows do not move into the subset; over a whole export the walk below finds it itself.
    holders: dict[str, str] = {}
    if records is not None:
        marks: dict[str, tuple[str, str]] = {}
        whole = CIFReader(cif_dir, narrative_version=narrative_version, patients=patients)
        for key, whole_record in whole.iter_records():
            whole_patient = str((whole_record.get("patient") or {}).get("patient_id") or "")
            if whole_patient and whole_record.get("family_history"):
                mark = (record_first_start(whole_record) or "9999-12-31", key)
                if whole_patient not in marks or mark < marks[whole_patient]:
                    marks[whole_patient] = mark
        holders = {whole_patient: mark[1] for whole_patient, mark in marks.items()}
    cs_rows: list[dict] = []
    cl_rows: list[dict] = []

    tables = [
        patients_rows,
        encounters_rows,
        diagnoses_rows,
        labs_rows,
        vitals_rows,
        orders_rows,
        mar_rows,
        proc_rows,
        rehab_rows,
        io_rows,
        adl_rows,
        nursing_rows,
        rx_rows,
        microbiology_rows,
        imm_rows,
        fh_rows,
        cs_rows,
        cl_rows,
    ]

    for record_id, record in reader.iter_records():
        starts = [len(t) for t in tables]
        patient = record.get("patient", {})
        patient_id = patient.get("patient_id", "")

        # Patients table
        name_data = patient.get("name", {})
        patients_rows.append(
            {
                "patient_id": patient_id,
                "family_name": name_data.get("family_name", ""),
                "given_name": name_data.get("given_name", ""),
                "display_name": name_data.get("display_name", ""),
                "age": age_on_or_stored(patient.get("date_of_birth"), _record_start(record), patient.get("age")),
                "sex": patient.get("sex"),
                "blood_type": patient.get("blood_type"),
                "height_cm": patient.get("height_cm"),
                "weight_kg": patient.get("weight_kg"),
                "bmi": patient.get("bmi"),
                "insurance_type": patient.get("insurance_type"),
                "smoking_status": patient.get("smoking_status"),
                "alcohol_use": patient.get("alcohol_use"),
                "chronic_conditions": "|".join(c.get("code", "") for c in patient.get("chronic_conditions", [])),
            }
        )

        # Encounters table
        is_readmission = record.get("is_readmission", False)
        prior_encounter_id = record.get("prior_encounter_id")
        readmission_number = record.get("readmission_number", 0)

        for enc in record.get("encounters", []):
            encounters_rows.append(
                {
                    "encounter_id": enc.get("encounter_id"),
                    "patient_id": patient_id,
                    "encounter_type": enc.get("encounter_type"),
                    "status": enc.get("status"),
                    "department_id": enc.get("department_id"),
                    "admission_datetime": enc.get("admission_datetime"),
                    "discharge_datetime": enc.get("discharge_datetime"),
                    "chief_complaint": enc.get("chief_complaint"),
                    "ward_id": enc.get("ward_id", ""),
                    "bed_number": enc.get("bed_number", ""),
                    "is_readmission": is_readmission,
                    "prior_encounter_id": prior_encounter_id or "",
                    "readmission_number": readmission_number,
                }
            )

        # Diagnoses table
        clinical_dx = record.get("clinical_diagnosis", {})
        condition = record.get("condition_event", {})
        enc_id = record.get("encounters", [{}])[0].get("encounter_id", "")
        # CIF stores diagnosis codes only (AD-30); resolve display names here via the
        # stored code + system in the target language. (CIF has no *_diagnosis_name field.)
        # the country's code mapping applies here as it does in the FHIR output: a code the country's system does not
        # list (a WHO-only code in a US record) is written as the code the country uses, and its name is that code's
        adm_code = clinical_dx.get("admission_diagnosis_code", "")
        adm_code = map_diagnosis_code(adm_code, country) if adm_code else ""
        adm_sys = clinical_dx.get("admission_diagnosis_system", "icd-10-cm")
        dis_code = clinical_dx.get("discharge_diagnosis_code", "")
        dis_code = map_diagnosis_code(dis_code, country) if dis_code else ""
        dis_sys = clinical_dx.get("discharge_diagnosis_system", "icd-10-cm")
        adm_name = lookup(adm_sys, adm_code, lang_for(country)) if adm_code else ""
        dis_name = lookup(dis_sys, dis_code, lang_for(country)) if dis_code else ""
        diagnoses_rows.append(
            {
                "patient_id": patient_id,
                "encounter_id": enc_id,
                "admission_diagnosis_code": adm_code,
                "admission_diagnosis_system": get_system_uri(adm_sys) if adm_code else "",
                "admission_diagnosis_name": adm_name,
                "discharge_diagnosis_code": dis_code,
                "discharge_diagnosis_system": get_system_uri(dis_sys) if dis_code else "",
                "discharge_diagnosis_name": dis_name,
                "diagnosis_correct": clinical_dx.get("diagnosis_correct", ""),
                "ground_truth_diseases": "|".join(condition.get("ground_truth_diseases", [])),
                "condition_type": condition.get("condition_type", ""),
                "complications": "|".join(_complication_names_from_cif(record.get("complications_occurred", []))),
                "deceased": record.get("deceased", False),
            }
        )

        # Lab results table
        for lab in record.get("lab_results", []):
            lab_code, lab_system = _lab_coding(lab, country)
            labs_rows.append(
                {
                    "patient_id": patient_id,
                    "lab_name": lab.get("lab_name", ""),
                    "lab_code": lab_code,
                    "lab_code_system": lab_system,
                    "result_datetime": lab.get("result_datetime"),
                    "value": lab.get("value"),
                    "unit": lab.get("unit"),
                    "flag": lab.get("flag"),
                }
            )

        # Vital signs table
        for vs in record.get("vital_signs", []):
            vitals_rows.append(
                {
                    "patient_id": patient_id,
                    "timestamp": vs.get("timestamp"),
                    "temperature": vs.get("temperature_celsius"),
                    "heart_rate": vs.get("heart_rate"),
                    "systolic_bp": vs.get("systolic_bp"),
                    "diastolic_bp": vs.get("diastolic_bp"),
                    "respiratory_rate": vs.get("respiratory_rate"),
                    "spo2": vs.get("spo2"),
                    "pain_score": vs.get("pain_score"),
                    "consciousness_level": vs.get("consciousness_level"),
                    "on_supplemental_oxygen": vs.get("on_supplemental_oxygen"),
                    "oxygen_flow_rate_lpm": vs.get("oxygen_flow_rate_lpm"),
                    "nursing_note": vs.get("nursing_note", ""),
                    "data_source": vs.get("data_source"),
                    "news2_score": vs.get("news2_score"),
                    "gcs_score": vs.get("gcs_score"),
                }
            )

        # Orders table
        order_code_by_id: dict[str, str] = {}
        for order in record.get("orders", []):
            order_code_by_id[str(order.get("order_id") or "")] = str(order.get("order_code") or "")
            otype = str(order.get("order_type") or "")
            if otype == "medication":
                o_code, o_system = _drug_coding(
                    str(order.get("display_name") or ""),
                    str(order.get("order_code") or ""),
                    country,
                    str(order.get("route") or ""),
                )
            elif otype == "lab":
                o_code, o_system = _lab_coding({"lab_name": order.get("display_name")}, country)
            else:
                o_code, o_system = str(order.get("order_code") or ""), ""
            orders_rows.append(
                {
                    "order_id": order.get("order_id"),
                    "patient_id": patient_id,
                    "encounter_id": order.get("encounter_id"),
                    "order_type": order.get("order_type"),
                    "display_name": order.get("display_name"),
                    "order_code": o_code,
                    "order_code_system": o_system,
                    "urgency": order.get("urgency"),
                    "ordered_datetime": order.get("ordered_datetime"),
                    "status": order.get("status"),
                    "clinical_intent": order.get("clinical_intent"),
                }
            )

        # Medication administration records (MAR)
        for mar in record.get("medication_administrations", []):
            drug_code, drug_system = _drug_coding(
                str(mar.get("drug_name") or ""),
                order_code_by_id.get(str(mar.get("order_id") or ""), ""),
                country,
                str(mar.get("route") or ""),
            )
            mar_rows.append(
                {
                    "patient_id": patient_id,
                    "order_id": mar.get("order_id"),
                    "drug_name": mar.get("drug_name"),
                    "drug_code": drug_code,
                    "drug_code_system": drug_system,
                    "scheduled_datetime": mar.get("scheduled_datetime"),
                    "actual_datetime": mar.get("actual_datetime"),
                    "status": mar.get("status"),
                    "dose": mar.get("dose"),
                    "route": mar.get("route"),
                    "administered_by": mar.get("administered_by"),
                    "hold_reason": mar.get("hold_reason"),
                }
            )

        # Procedures
        for proc in record.get("procedures", []):
            proc_name, proc_system = _procedure_name_and_system(proc, country)
            proc_rows.append(
                {
                    "patient_id": patient_id,
                    "procedure_id": proc.get("procedure_id"),
                    "procedure_name": proc_name,
                    "procedure_code": proc.get("procedure_code"),
                    "procedure_code_system": proc_system,
                    "start_datetime": proc.get("start_datetime"),
                    "end_datetime": proc.get("end_datetime"),
                    "duration_minutes": proc.get("duration_minutes"),
                    "anesthesia_type": proc.get("anesthesia_type"),
                    "asa_class": proc.get("asa_class"),
                    "estimated_blood_loss_ml": proc.get("estimated_blood_loss_ml"),
                    "primary_surgeon_id": proc.get("primary_surgeon_id"),
                }
            )

        # Rehab sessions
        for rehab in record.get("rehab_sessions", []):
            rehab_rows.append(
                {
                    "patient_id": patient_id,
                    "session_id": rehab.get("session_id"),
                    "therapy_type": rehab.get("therapy_type"),
                    "therapist_id": rehab.get("therapist_id"),
                    "session_date": rehab.get("session_date"),
                    "duration_minutes": rehab.get("duration_minutes"),
                    "day_post_op": rehab.get("day_post_op"),
                    "activities": "|".join(rehab.get("activities", [])),
                    "patient_participation": rehab.get("patient_participation"),
                    "pain_score": rehab.get("pain_score"),
                    "functional_progress": rehab.get("functional_progress"),
                }
            )

        # Intake/Output records
        for io in record.get("intake_output_records", []):
            io_rows.append(
                {
                    "patient_id": patient_id,
                    "date": io.get("date"),
                    "intake_iv_ml": io.get("intake_iv_ml"),
                    "intake_oral_ml": io.get("intake_oral_ml"),
                    "output_urine_ml": io.get("output_urine_ml"),
                    "output_drain_ml": io.get("output_drain_ml"),
                    "net_balance_ml": io.get("net_balance_ml"),
                }
            )

        # ADL assessments
        for adl in record.get("adl_assessments", []):
            adl_rows.append(
                {
                    "patient_id": patient_id,
                    "date": adl.get("date"),
                    "barthel_score": adl.get("barthel_score"),
                    "feeding": adl.get("feeding"),
                    "bathing": adl.get("bathing"),
                    "transfers": adl.get("transfers"),
                    "mobility": adl.get("mobility"),
                    "stairs": adl.get("stairs"),
                }
            )

        # Nursing risk assessments (Braden scale + Morse fall risk)
        for nra in record.get("nursing_risk_assessments", []):
            nursing_rows.append(
                {
                    "patient_id": patient_id,
                    "date": nra.get("date"),
                    "braden_total": nra.get("braden_total"),
                    "morse_total": nra.get("morse_total"),
                    "fall_risk_level": nra.get("fall_risk_level"),
                }
            )

        # Microbiology (one row per susceptibility result; one row if no growth)
        # test_code/test_code_system + antibiotic_code/antibiotic_code_system are
        # resolved via the same country-gated single source of truth the FHIR
        # builder uses (resolve_culture_code/resolve_susceptibility_code in
        # fhir_r4/labs/microbiology.py), so CSV and FHIR output stay consistent for JP
        # (TODO.md 2026-07-04).
        for mb in record.get("microbiology", []):
            test_code, test_code_system = resolve_culture_code(
                mb.get("specimen", ""), mb.get("test_loinc", ""), country
            )
            base = {
                "patient_id": patient_id,
                "encounter_id": mb.get("encounter_id"),
                "specimen": mb.get("specimen"),
                "specimen_snomed": mb.get("specimen_snomed"),
                "test_code": test_code,
                "test_code_system": test_code_system,
                "collected_datetime": mb.get("collected_datetime"),
                "reported_datetime": mb.get("reported_datetime"),
                "growth": mb.get("growth"),
                "organism_snomed": mb.get("organism_snomed"),
                "quantitation": mb.get("quantitation"),
            }
            susceptibilities = mb.get("susceptibilities") or []
            if susceptibilities:
                for s in susceptibilities:
                    abx_code, abx_code_system = resolve_susceptibility_code(s.get("antibiotic_loinc", ""), country)
                    microbiology_rows.append(
                        {
                            **base,
                            "antibiotic_code": abx_code,
                            "antibiotic_code_system": abx_code_system,
                            "interpretation": s.get("interpretation"),
                        }
                    )
            else:
                microbiology_rows.append(
                    {
                        **base,
                        "antibiotic_code": "",
                        "antibiotic_code_system": "",
                        "interpretation": "",
                    }
                )

        # Immunizations
        for imm in record.get("immunizations", []):
            imm_rows.append(
                {
                    "patient_id": patient_id,
                    "vaccine_cvx": imm.get("vaccine_cvx"),
                    "occurrence_date": imm.get("occurrence_date"),
                    "status": imm.get("status"),
                    "dose_number": imm.get("dose_number"),
                }
            )

        # Family history (one row per relative-condition; patient-level, held for the earliest record of the patient)
        if patient_id and record.get("family_history") and (records is None or holders.get(patient_id) == record_id):
            mark = (record_first_start(record) or "9999-12-31", record_id)
            held = family_history.get(patient_id)
            if held is None or mark < held[:2]:
                rows: list[dict] = []
                for fam in record.get("family_history", []):
                    rel = get_attr_or_key(fam, "relationship", "")
                    sex = get_attr_or_key(fam, "sex", "")
                    dec = get_attr_or_key(fam, "deceased", False)
                    codes = get_attr_or_key(fam, "condition_codes", [])
                    for code in codes or []:
                        rows.append(
                            {
                                "patient_id": patient_id,
                                "relationship": rel,
                                "sex": sex,
                                "deceased": dec,
                                "condition_code": code,
                            }
                        )
                family_history[patient_id] = (mark[0], record_id, rows)

        # Code status (one row per qualifying encounter)
        cs = record.get("code_status")
        if cs:
            enc0 = (record.get("encounters") or [{}])[0]
            cs_rows.append(
                {
                    "patient_id": patient_id,
                    "encounter_id": enc0.get("encounter_id", ""),
                    "code": cs,
                    "display": snomed_text(cs, lang_for(country)),
                }
            )

        # JP 要介護度 (care level)
        cl = record.get("care_level")
        if cl:
            cl_rows.append(
                {"patient_id": patient_id, "code": cl, "display": lookup("jp-care-level", cl, lang_for(country))}
            )

        # Discharge prescription
        rx = record.get("discharge_prescription")
        if rx and rx.get("items"):
            for item in rx["items"]:
                rx_code, rx_system = _drug_coding(
                    str(item.get("drug_name") or item.get("drug") or ""), "", country, str(item.get("route") or "")
                )
                rx_rows.append(
                    {
                        "patient_id": patient_id,
                        "prescription_id": rx.get("prescription_id"),
                        "prescriber_id": rx.get("prescriber_id"),
                        # Issue #450: fall back to the legacy
                        # `drug` key so pre-migration outpatient renewals with
                        # `{drug: ..., duration_days: ...}` shape still populate
                        # drug_name. Matches the fallback pattern used by
                        # `simulator/helpers.py:103`,
                        # `document/narrative/passes.py:_o` and
                        # `hospital_course_extractor.py`. Outpatient side has
                        # since been unified to the inpatient
                        # `{drug_name, dose, route, duration_days}` shape in
                        # the same PR, so on future runs the fallback path is
                        # inert; it remains as a defensive read-side guard.
                        "drug_name": item.get("drug_name") or item.get("drug"),
                        "drug_code": rx_code,
                        "drug_code_system": rx_system,
                        "dose": item.get("dose"),
                        "route": item.get("route"),
                        "duration_days": item.get("duration_days"),
                    }
                )

        # Every row written for this record carries the record's key
        for table, start in zip(tables, starts, strict=True):
            for i in range(start, len(table)):
                table[i] = _with_record_id(table[i], record_id)

    # The family history of each patient, under the record it is held for.
    for patient_id, (_start, record_id, rows) in sorted(family_history.items()):
        fh_rows.extend(_with_record_id(row, record_id) for row in rows)

    # Write CSVs
    _write_csv(os.path.join(output_dir, "patients.csv"), patients_rows)
    _write_csv(os.path.join(output_dir, "encounters.csv"), encounters_rows)
    _write_csv(os.path.join(output_dir, "diagnoses.csv"), diagnoses_rows)
    _write_csv(os.path.join(output_dir, "lab_results.csv"), labs_rows)
    _write_csv(os.path.join(output_dir, "vital_signs.csv"), vitals_rows)
    _write_csv(os.path.join(output_dir, "orders.csv"), orders_rows)
    _write_csv(os.path.join(output_dir, "medication_administrations.csv"), mar_rows)
    _write_csv(os.path.join(output_dir, "procedures.csv"), proc_rows)
    _write_csv(os.path.join(output_dir, "rehab_sessions.csv"), rehab_rows)
    _write_csv(os.path.join(output_dir, "intake_output.csv"), io_rows)
    _write_csv(os.path.join(output_dir, "adl_assessments.csv"), adl_rows)
    _write_csv(os.path.join(output_dir, "nursing_risk.csv"), nursing_rows)
    _write_csv(os.path.join(output_dir, "prescriptions.csv"), rx_rows)
    _write_csv(os.path.join(output_dir, "microbiology.csv"), microbiology_rows)
    _write_csv(os.path.join(output_dir, "immunizations.csv"), imm_rows)
    _write_csv(os.path.join(output_dir, "family_history.csv"), fh_rows)
    _write_csv(os.path.join(output_dir, "code_status.csv"), cs_rows)
    _write_csv(os.path.join(output_dir, "care_level.csv"), cl_rows)


def _with_record_id(row: dict, record_id: str) -> dict:
    """``row`` with ``record_id`` placed right after ``patient_id`` (first column when the row has none)."""
    out: dict = {} if "patient_id" in row else {"record_id": record_id}
    for k, v in row.items():
        out[k] = v
        if k == "patient_id":
            out["record_id"] = record_id
    return out


def _lab_coding(lab: dict, country: str) -> tuple[str, str]:
    """``(code, system URI)`` of a lab result, from the same coding strategy
    as the FHIR Observation (Issue #2303)."""
    from clinosim.modules.output.fhir_r4.labs.coding_strategy import select_lab_coding_strategy

    lab_name = str(lab.get("lab_name") or "")
    if not lab_name:
        return "", ""
    codings = select_lab_coding_strategy(lab_name, country).emit_codings(
        lab_name=lab_name, order={}, result=lab, country=country
    )
    first = codings[0] if codings else {}
    return str(first.get("code") or ""), str(first.get("system") or "")


def _drug_coding(drug_name: str, order_code: str, country: str, route: str = "") -> tuple[str, str]:
    """``(code, system URI)`` of a medication, from the FHIR builder's single
    drug resolution point (``_resolve_medication_concept``; Issue #2303)."""
    from clinosim.modules.output.fhir_r4.medications.medications import _resolve_medication_concept

    if not drug_name:
        return "", ""
    concept, _ = _resolve_medication_concept(drug_name, order_code or "", country, route=route)
    coding = (concept.get("coding") or [{}])[0]
    return str(coding.get("code") or ""), str(coding.get("system") or "")


def _procedure_name_and_system(proc: dict, country: str) -> tuple[str, str]:
    """Procedure display in the country's language and its code-system URI.

    Honours ``procedure_system_key`` (e.g. SNOMED-coded screenings) before the
    country default (K-codes / CPT); falls back to the extractor's name
    resolution, then the procedure type (Issue #2303).
    """
    from clinosim.modules.output.hospital_course_extractor import _resolve_procedure_name

    lang = lang_for(country)
    code = str(proc.get("procedure_code") or "")
    system_key = str(proc.get("procedure_system_key") or "") or system_key_for("procedure", country)
    name = (display(system_key, code, lang) if code else None) or _resolve_procedure_name(proc, lang)
    return name, get_system_uri(system_key) if code else ""


def _write_csv(filepath: str, rows: list[dict]) -> None:
    if not rows:
        return
    with open(filepath, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
