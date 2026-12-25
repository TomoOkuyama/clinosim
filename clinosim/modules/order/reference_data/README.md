# `clinosim/modules/order/reference_data/` — how to read these files

These YAML files hold the rules of the order module: how an order is dosed, when it is stopped or replaced, and which orders belong to ward care. Every file starts with a header of seven labelled comments (What it is, Affects, Read by, How to edit, Units, Source, Terms); read that first. General terms are in [`docs/reference/glossary.md`](../../../../docs/reference/glossary.md).

All files are edited as text only (loading and re-dumping YAML loses the comments). The `metadata:` block at the top (`kind`, `name`, `source`) is dropped at load; `source: clinosim` means the content was written for this simulator. Drug keys are drug ids or classes of the drug catalog (`clinosim/codes/data/drugs.yaml`); country keys are upper-case codes (`US`, `JP`).

## The files

| File | What it holds |
|---|---|
| `admission_order_sets.yaml` | Which admission order types are ward care (not first workup). |
| `dose_range_resolution.yaml` | Which end of a written dose range becomes the order's dose. |
| `pediatric_dosing.yaml` | Weight-based child doses, fluid volumes and newborn rules. |
| `label_dose_limits.yaml` | Per-country package-insert dose limits of take-home and ED drugs. |
| `calvert_dosing.yaml` | Constants of the Calvert carboplatin formula. |
| `insulin_initiation.yaml` | Starting basal insulin dose of an insulin-naive patient. |
| `anticoagulant_reversal.yaml` | Antidote choice and dose when an anticoagulated patient is admitted with a bleed. |
| `antibiotic_step_down.yaml` | When an IV antibiotic is switched to the oral drug (criteria sets). |
| `archetype_antibiotic_course.yaml` | When an IV antibiotic that a course archetype started (such as meropenem of a deterioration) ends: the patient's response. |
| `maintenance_iv_fluid.yaml` | When the standing maintenance IV fluid is stopped. |
| `crystalloid_course.yaml` | How long a fluid challenge (AKI crystalloid) lasts and what ends it early. |
| `volume_gated_orders.yaml` | The rule for a protocol drug ordered only for a fluid-overloaded patient (AKI furosemide): the order hour and when the course ends. |
| `medication_supersede.yaml` | When a new order replaces an earlier one. |
| `stop_reasons.yaml` | Each stop reason classed as `replaced` or `ended`. |
| `permissive_hypertension_hold.yaml` | Blood-pressure drugs held during permissive hypertension after a stroke. |
| `prn_bronchodilator_trigger.yaml` | Vital-sign thresholds at which an as-needed inhaler is given. |

## Dose entries

`mg_per_kg` is milligrams per kilogram of body weight per dose; `max_mg` caps the dose; `min_age_months` is the youngest age at which the drug is given. A written adult dose is never exceeded.

## Tests

`pytest -q -n 4 tests/unit/modules/order`
