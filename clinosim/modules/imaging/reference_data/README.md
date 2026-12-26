# `clinosim/modules/imaging/reference_data/` — how to read these files

These YAML files hold the data of the imaging module: which body parts and machine types exist, the codes that name each study, the words of the radiology reports and the rules that keep a stay's imaging consistent. Every file starts with a header of seven labelled comments (What it is, Affects, Read by, How to edit, Units, Source, Terms); read that first. General terms are in [`docs/reference/glossary.md`](../../../../docs/reference/glossary.md).

All files are edited as text only (never load and re-dump them, which would lose the comments). The `metadata:` block at the top of each file (`kind`, `name`, `source`) is dropped when the file is loaded; `source: clinosim` means the content was written for this simulator, not copied from a publication. A misspelt key or an unknown body site or machine type stops loading.

## Vocabulary shared by the files

| Word | Meaning |
|---|---|
| Modality | The type of imaging machine: `CR` plain X-ray, `CT` computed tomography, `MR` MRI, `US` ultrasound, `XA` X-ray angiography, `RF` fluoroscopy (live X-ray), `ECG` electrocardiogram, `MG` mammography. The set is fixed by the program. |
| Body site | The part of the body imaged (`chest`, `head`, `knee`, ...). The set is fixed by the program; `paired: true` marks a part that exists on both sides. |
| View | The projection or plane of an image (`PA`, `Lateral`, `axial`, ...). Every view must have a display name in `view_labels.yaml`. |
| Study key | `<modality>_<body_site>`, for example `CR_chest` (chest X-ray) or `CT_head`, used by `impression_templates.yaml`. |
| Procedure code key | `<modality>_<variant>` under a body site in `body_sites.yaml`, for example `CT_non_contrast` or `CTA` (CT angiography), carrying the LOINC, CPT and Japanese K-code of that procedure. |

## The files

| File | What it holds |
|---|---|
| `report_diseases.yaml` | The diseases and conditions that get imaging studies and reports; `impression_templates.yaml` names the same ones. |
| `modalities.yaml` | Machine types: image counts, default views per body site, report read time and the window in which two orders are one scan, in minutes. |
| `body_sites.yaml` | Body sites: SNOMED CT code and the procedure codes of each kind of study. |
| `view_labels.yaml` | English and Japanese display names of every view. |
| `exam_region_patterns.yaml` | Order-name patterns that name a region or a reason (for example `CT pulmonary angiography`). |
| `bedside_examinations.yaml` | Orders on the imaging list that are bedside examinations and get no imaging study. |
| `impression_templates.yaml` | The findings and impression text of the radiology reports, by disease and study, en and ja. |
| `imaging-impression-keywords.yaml` | The word lists that decide Normal or Abnormal for a report text. |
| `follow_up_consistency.yaml` | How long an abnormal read of a body site carries over to a later study. |
| `cardiac_reports.yaml` | The content rules of ECG, coronary angiography and echocardiography reports. |

## Adding a study of a new kind

1. Make sure the body site exists in `body_sites.yaml` and add the procedure code key (check the LOINC code with tx.fhir.org; quote the code as a string).
2. Add the modality's default views and image count for that body site in `modalities.yaml`, and any new view in `view_labels.yaml`.
3. Add the report wording in `impression_templates.yaml` (normal and abnormal, en and ja).
4. Run `pytest -q -n 4 tests/unit/modules/imaging`.
