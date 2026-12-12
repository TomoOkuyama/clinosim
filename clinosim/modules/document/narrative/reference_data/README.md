# `clinosim/modules/document/narrative/reference_data/`: how to read these files

This directory holds one file, `chief_complaint_variants.yaml`: alternative Japanese wordings of the chief complaint (the patient's own statement of why they came) for each disease. The layout shared by the document data files (the `metadata:` block, language maps, placeholders, hash-based choice of a variant, edit-as-text rule) is explained in [`../../reference_data/README.md`](../../reference_data/README.md). The terms are explained in [`docs/reference/glossary.md`](../../../../../docs/reference/glossary.md).

A variant is either a bare string (always allowed) or a mapping with `text` and optional conditions: `min_age` / `max_age` (years), `onset_types` (acute, subacute, gradual), `onset_stated` and `encounter_types`. The first entry of a disease is its standard complaint and has no conditions.
