# docs/

Landing page for the `clinosim` documentation folder.

The full documentation site is published at
<https://tomookuyama.github.io/clinosim/>. This README is the
GitHub-folder-view companion — a map of what's in each subdirectory
and what to open first.

## For users

Start here if you're evaluating or using clinosim:

- **[getting-started/](getting-started/)** — installation, first cohort
  generation, and the 30-second smoke test.
- **[getting-started/configuration.md](getting-started/configuration.md)** —
  full CLI-flag and environment-variable reference.
- **[getting-started/first-cohort.md](getting-started/first-cohort.md)** —
  reading the FHIR output, a physiology-driven PT-INR walkthrough.
- **[reference/incremental-generation.md](reference/incremental-generation.md)** —
  adding days to a saved dataset: `clinosim simulate --resume HOME --end 2025-07-31`
  continues a run saved with `--save-state HOME` and writes only what changed.
- **[index.md](index.md)** — top-level project overview (mirrors the
  landing page of the docs site).
- **[eval.md](eval.md)** — the `clinosim eval` framework: what it scores
  and how to interpret the report.
- **[eval-rules.md](eval-rules.md)** — the per-axis rules the eval
  engine enforces.
- **[jp-clins.md](jp-clins.md)** — Japan Clinical Information Sharing
  (JP-CLINS) profile support and how JP cohorts differ from US.
- **[roadmap.md](roadmap.md)** — pointer to the GitHub Issues that
  track upcoming work (how to read the issue tracker, which is the live roadmap).
- **[clinical_documents.md](clinical_documents.md)** — what document
  types clinosim generates and where they live in the CIF.
- **[fhir-server-ingestion.md](fhir-server-ingestion.md)** — importing
  clinosim output into HAPI / IRIS / other FHIR servers.
- **[synthea-comparison.md](synthea-comparison.md)** — how clinosim
  differs from [Synthea](https://synthetichealth.github.io/synthea/)
  and when to reach for which.
- **[benchmarks.md](benchmarks.md)** — `clinosim benchmark`: baseline
  ML prediction benchmarks (sepsis, AKI onset) over generated cohorts.
- **[add-your-country.md](add-your-country.md)** — how to add a new
  country locale pack (YAML files, registration, FHIR profiles).

## For contributors

- **[../AGENTS.md](../AGENTS.md)** — canonical agent + contributor
  instructions. **Read this first before opening a PR.**
- **[../CONTRIBUTING.md](../CONTRIBUTING.md)** — human-facing PR
  workflow, DCO sign-off, CI matrix.
- **[CONTRIBUTING-modules.md](CONTRIBUTING-modules.md)** — the
  module-boundary rules that new modules must follow.
- **[architecture/](architecture/)** — design principles, per-module
  architecture notes, and the ADR history (split out of `DESIGN.md`).
- **[design-guides/](design-guides/)** — long-form design guides,
  including the project-concept and implementation-rules docs that
  `AGENTS.md` links to for depth.
- **[design-notes/](design-notes/)** — smaller design memos filed
  against specific decisions.
- **[reference/](reference/)** — small stable references
  (constants, tables, external system URLs).
- **[development/](development/)** — release / publish / development
  runbooks (e.g. `release-checklist.md`, `publishing-to-pypi.md`).
- **[governance/](governance/)** — project governance model.

## Working notes

These folders hold in-flight and historical artefacts. Contributors
looking at recent work land here; readers looking for stable references
should NOT start here.

- **[audit-cycles/](audit-cycles/)** — the per-cycle audit reports
  plus the by-design registry.
- **[reviews/](reviews/)** — data-quality-review outputs on specific
  changes; historical.
- **[superpowers/](superpowers/)** — in-flight and archived plan +
  spec files for larger changes (agents-driven planning artefact).

## Archives

- **[history/](history/)** — retired artefacts: old scratchpad code,
  early proof-of-concept files, replaced designs. Kept for the reflog;
  contributors don't need to read this.

## Not in this folder

- **Root READMEs** — `../README.md`, `../CHANGELOG.md`, `../DESIGN.md`
  (a short landing pointer to [architecture/](architecture/), where
  the design principles, architecture notes and ADR history live)
- **Per-module docs** — every module under `../clinosim/modules/`
  has its own `README.md` describing its inputs/outputs and any
  invariants specific to that module.
- **Test conventions** — `../tests/README.md`.

## Contributing to these docs

Follow the file-suffix rule in
[`design-guides/documentation-and-code-quality-policy.md`](design-guides/documentation-and-code-quality-policy.md)
§1: English default (no suffix), Japanese variant `*.ja.md`. Add new user-
facing docs under `reference/`, new design notes under `design-notes/`,
new architecture guides under `design-guides/`.
