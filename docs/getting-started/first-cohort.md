# Your first cohort — reading the FHIR output

This walkthrough shows what one physiology-driven lab value looks like in clinosim's FHIR R4 output. It follows on from [`quick-start.md`](quick-start.md).

## Generate the JP warfarin cohort

```bash
clinosim simulate --country JP --population 400 --seed 42 \
  --start 2026-01-01 --end 2026-03-31 \
  --output ./out-jp --format fhir-r4
```

`--country JP` requires the Japanese terminologies (the ICD-10 names, the medical procedure master and the JP Core / JP-CLINS packages): run `clinosim terminology fetch --country jp` once ([Terminologies: obtaining and updating](terminologies.md)); without them the run exits with an error that names this command.

Pick a patient on chronic warfarin for atrial fibrillation. `fhir_r4/Observation.ndjson` will contain a PT-INR entry like the one below (abridged; `identifier`, `category`, `encounter`, `performer`, `specimen` etc. omitted). A population of 400 is used because a smaller cohort may contain no patient on warfarin. The excerpt is from this command with the JP-CLINS packages installed (it takes a few minutes), so the lab code is the 17-digit JLAC10 code of the JP-CLINS CoreLabo code system.

```json
{
  "resourceType": "Observation",
  "id": "lab-eb7e12ecc27c",
  "meta": { "profile": [
    "http://jpfhir.jp/fhir/core/StructureDefinition/JP_Observation_LabResult",
    "http://jpfhir.jp/fhir/core/StructureDefinition/JP_Observation_Common",
    "http://jpfhir.jp/fhir/eCS/StructureDefinition/JP_Observation_LabResult_eCS"
  ]},
  "status": "final",
  "code": {"coding": [
    { "system": "http://jpfhir.jp/fhir/clins/CodeSystem/JLAC10/JP_CLINS_ObsLabResult_CoreLabo_CS",
      "code": "2B030000002299857", "display": "PT-INR" },
    { "system": "http://jpfhir.jp/fhir/clins/CodeSystem/JP_CLINS_ObsLabResult_LocalCode_CS",
      "code": "PT_INR", "display": "プロトロンビン時間(PT-INR)" }
  ], "text": "プロトロンビン時間(PT-INR)"},
  "subject": {"reference": "Patient/pt-d8b0f7995853"},
  "effectiveDateTime": "2026-02-16T10:39:36+09:00",
  "valueQuantity": {"value": 2.2, "unit": "{INR}",
    "system": "http://unitsofmeasure.org", "code": "{INR}"},
  "referenceRange": [{
    "low": {"value": 1.6, "unit": "{INR}"}, "high": {"value": 2.6, "unit": "{INR}"},
    "text": "治療域（ワルファリン、70歳以上）"
  }],
  "interpretation": [{"coding": [{
    "system": "http://terminology.hl7.org/CodeSystem/v3-ObservationInterpretation",
    "code": "N"
  }]}]
}
```

## Why this matters

Notice: the INR value `2.2` was not sampled from a "PT-INR normal range". The physiology engine detected warfarin from the chronic-medication list and placed this patient inside the therapeutic band (2.0 – 3.0, or 1.6 – 2.6 from age 70), and the reference range is the warfarin therapeutic range for the patient's age group, so the value is flagged `N`.

- Change the seed → a different but still-therapeutic value.
- Remove the warfarin → a normal (~1.0) INR next run.

That is what "clinical coherence by construction" means in practice.

## Where to look in the output

| File | Contains |
| --- | --- |
| `Patient.ndjson` | Demographics, identifiers |
| `Coverage.ndjson` | Insurance (JP: 被保険者番号, on by default; `--no-jp-insurance` omits it) |
| `Encounter.ndjson` | Admissions, discharges, encounter periods |
| `Observation.ndjson` | Labs, vitals — including the PT-INR shown above |
| `MedicationRequest.ndjson` | Warfarin order that drove the INR band |
| `Condition.ndjson` | Atrial fibrillation (the indication for warfarin) |

## Next steps

- Full CLI reference: [`configuration.md`](configuration.md).
- Architecture behind the physiology model: [`../architecture/README.md`](../architecture/README.md).
- Public cohort scoring gate: [`../eval.md`](../eval.md).
