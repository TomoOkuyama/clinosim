# Installation

## As a user (recommended)

Install the packaged version from PyPI:

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install clinosim
clinosim --help
```

To track unreleased changes, install straight from GitHub:

```bash
pip install "git+https://github.com/TomoOkuyama/clinosim.git@master"
clinosim --help
```

## As a developer (editable install with dev deps)

```bash
git clone https://github.com/TomoOkuyama/clinosim.git
cd clinosim
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

## Requirements

- Python 3.11+
- Main dependencies: numpy, scipy, pydantic, pyyaml, httpx, mpmath
- **JP generation (`--country JP`)** needs the Japanese terminologies: the ICD-10 names, the medical procedure master and the JP Core / JP-CLINS FHIR packages. They are not bundled with clinosim or the PyPI package; fetch them once with `clinosim terminology fetch --country jp`. Without them a JP run (and `dataset build jp-100` / `jp-1000`) exits with an error that names this command. US generation needs nothing to be fetched. Where the files go, offline use and updating: [Terminologies: obtaining and updating](terminologies.md).
- **Optional:**
    - Ollama for local LLM narrative generation
    - The `clinosim[parquet]` extra (pyarrow + pandas) is a placeholder:
      CIF Parquet output is not implemented yet (design only); CIF is
      written as JSON
    - `pip install "clinosim[docs]"` to build this documentation site
      locally with `mkdocs serve`

## Sanity check

The dataset presets ship with the package (from `datasets/` at the
repository root), so `clinosim dataset` works from a pip install as
well as from a source checkout.

```bash
clinosim --help                                 # top-level CLI banner
clinosim dataset list                           # 4 shipped presets
clinosim dataset build jp-100 --output ./test   # about a minute
```
