# clinosim

**Clinically Realistic Hospital Data Simulator** — Generate FHIR R4 EHR
data from a virtual hospital.

!!! warning "Personal project disclaimer"
    This is an independent personal project and is **not** an official
    product of any company or organization.

!!! warning "Synthetic data only"
    All output is **fully synthetic**. clinosim does not ingest,
    reference, or reproduce any real patient data or PHI/PII. The output
    is **not intended for clinical use** and must not be relied upon for
    any diagnostic, therapeutic, or care decision.

---

## What is clinosim?

Most synthetic-EHR tools produce records by sampling from disease
distributions. **clinosim runs the disease.** Every patient carries a
hidden multi-variable physiological state
(`clinosim/types/clinical.py::PhysiologicalState`), and every lab /
vital / medication is derived from that state.

Four concrete differentiators:

- **Clinical coherence by construction.** Not a post-hoc filter — the
  physiology model makes incoherent labs impossible.
- **JP + US natively.** JP Core profiles on every FHIR resource type
  that has one in JP output, JLAC10 / MHLW YJ codes, JP names / addresses /
  insurance out of the box.
- **YAML-driven extension.** 36 inpatient diseases + 48 ED / outpatient
  conditions are all data files, not code.
- **Longitudinal state evolution.** AR(1) HbA1c trajectory, Markov
  stage ladders (CKD / CCS / NYHA / CDR / GOLD / cancer AJCC/BCLC),
  HTN + lipid treatment escalation, and OSA G47.30 CPAP device +
  polysomnography — all composed from one engine against per-attribute
  yaml declarations (`clinosim/modules/longitudinal/`).

---

## Get started

```bash
pip install clinosim                                     # latest release from PyPI
# or, for unreleased master: pip install "git+https://github.com/TomoOkuyama/clinosim.git@master"

clinosim terminology fetch --country jp                  # Japan only, once: fetches the Japanese terminologies
clinosim dataset build jp-100 --output ./jp-100          # about a minute
clinosim eval -d ./jp-100                                # score it
```

US needs no fetch: `clinosim dataset build us-100 --output ./us-100`. Full walk-through: [Quick start](getting-started/quick-start.md).

### Add days to a dataset (incremental generation)

A run saved with `--save-state HOME` can be continued to a later date with `--resume HOME`. A resume writes only what changed since the previous run (new and changed resources, and the list of deleted ones), and `clinosim load` applies it to a FHIR server, so a daily job can keep a dataset and a server up to date. A saved state can be continued only by the clinosim version and commit that wrote it.

```bash
clinosim simulate --country US -p 100 --seed 42 --start 2025-01-01 --end 2025-06-30 --format fhir-r4 --save-state ./home
clinosim simulate --resume ./home --end 2025-07-31   # output: ./home/deltas/2025-07-31/
```

Guide: [Incremental generation](reference/incremental-generation.md).

---

## Where to go next

<div class="grid cards" markdown>

-   :material-book-open-outline: **Concepts**

    ---

    How the population → CIF → FHIR pipeline works end to end.

    [→ Data generation walkthrough](design-guides/data-generation-walkthrough.md)

-   :material-database-outline: **Datasets**

    ---

    Four named preset datasets (US/JP × 100/1000) + how to build your own.

    [→ Datasets reference](reference/datasets.md)

-   :material-shield-check-outline: **Using the data**

    ---

    Datasheet, ground truth versus observed fields, label leakage, splits, determinism, and what the data is calibrated to.

    [→ Using the data](reference/using-the-data.md) · [Datasheet](reference/datasheet.md) · [Validation and limitations](reference/validation-and-limitations.md)

-   :material-chart-line: **Evaluation**

    ---

    Score any generated cohort on structural / clinical / locale axes.

    [→ `clinosim eval`](eval.md)

-   :material-code-braces: **Guides**

    ---

    How to add a module, extend a disease YAML, or wire a new FHIR
    builder.

    [→ Adding a module](CONTRIBUTING-modules.md)

-   :material-stethoscope: **For clinicians**

    ---

    Find, change and check the clinical content of your specialty (diseases,
    drugs, labs, nursing) without programming.

    [→ For clinicians](clinical/README.md)

</div>

---

## Comparing to Synthea

[Synthea](https://synthetichealth.github.io/synthea/) tackles synthetic
EHR from a state-transition angle; clinosim from a physiology-simulation
angle. Full side-by-side in [Synthea comparison](synthea-comparison.md).

---

## License

MIT. See the [LICENSE](https://github.com/TomoOkuyama/clinosim/blob/master/LICENSE) at the repository root.
