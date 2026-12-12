<!-- Extracted from `README.md` (Issue #568 PR A2). Update the pointer in README when this file's heading changes. -->

# Datasets

Four named dataset presets live under
[`datasets/`](https://github.com/TomoOkuyama/clinosim/tree/master/datasets/) — small (US/JP × 100) for smoke tests and
demos, medium (US/JP × 1000) for ML development. All at seed 42 and
reproducibly buildable from the CLI:

```bash
clinosim dataset list                                    # enumerate presets
clinosim dataset build jp-100 --output ./jp-100          # build one preset
```

| Preset | Country | Population | Period | Release tarball (v0.7.5) |
|---|---|---:|---:|---:|
| [`us-100`](https://github.com/TomoOkuyama/clinosim/tree/master/datasets/us-100/)   | US | 100  | 3 months | 1.3 MB  |
| [`us-1000`](https://github.com/TomoOkuyama/clinosim/tree/master/datasets/us-1000/) | US | 1000 | 6 months | 18.7 MB |
| [`jp-100`](https://github.com/TomoOkuyama/clinosim/tree/master/datasets/jp-100/)   | JP | 100  | 3 months | 0.46 MB |
| [`jp-1000`](https://github.com/TomoOkuyama/clinosim/tree/master/datasets/jp-1000/) | JP | 1000 | 6 months | 25.5 MB |

Each preset ships with a dataset card in HuggingFace format
(`datasets/<name>/README.md`) so it can be pushed to the HF Hub with no
metadata rework. Cite the exact clinosim version you built the data with
(see `CITATION.cff` at the repository root).

Read the [datasheet](datasheet.md) (motivation, composition, uses,
limitations, the third-party terminologies in the data), [Using the
data](using-the-data.md) (ground truth versus observed fields, label
leakage, splits, determinism, a loading recipe) and [Validation and
limitations](validation-and-limitations.md) before you rely on a preset.
"Population" is the size of the sampled catchment; the output holds only
the persons with at least one record in the window.

Every tagged release's CI workflow builds all
four presets and attaches them as GitHub Release assets, so the
tagged datasets are pinned to a specific `clinosim` version. To
reproduce (or rebuild against unreleased master), use
`clinosim dataset build` locally.

To load a dataset into a FHIR server (HAPI FHIR, etc.), see
[`../fhir-server-ingestion.md`](../fhir-server-ingestion.md).

---
