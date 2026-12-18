# `tests/e2e/` — End-to-end simulation integration suite

Opt-in pytest tier (`pytest -m e2e`) that runs the full simulation pipeline on representative cohorts and checks the aggregate output. Covers the population run (`run_beta`), the seed-42 structural golden (`run_alpha`), the forced-scenario path, a US run and the JP resident-identifier pipeline.

## Scope — what belongs here

- **Full-cohort simulation**: tests that call `run_beta(...)` or `run_forced(...)` (what `clinosim simulate` runs) with a small-but-complete cohort (typically p=10-100).
- **Cross-cohort invariants**: aggregate distributions, cross-locale differences (US vs JP length of stay, names, code systems).
- **Output shape**: the CIF, CSV and FHIR files written for such a cohort.
- **Alpha vs beta engine invariants**: the seed-42 structural golden and the population run.

## Not in scope — belongs in `tests/regression/`

- AD-66 patient-profile golden snapshots (per-profile narrative + structure byte-fidelity).
- Tests anchored on a single `tests/fixtures/patient_profiles/*.yaml` fixture.

## Where it runs

- **Every PR** (`.github/workflows/ci.yml`, job `fast-tests`): `test_alpha_golden.py` and `test_identity_jp.py` (about 1 minute together locally).
- **Nightly** (`.github/workflows/nightly.yml`, job `e2e-slow`): `test_forced_scenario.py` (~3.5 min locally), `test_us_mode.py` (~6 min) and `test_beta.py` (~7.5 min).

A new e2e file goes into one of the two lists: the PR job if it runs in about a minute, otherwise the nightly job.

The two directories are intentionally separate because the pytest markers (`e2e` vs `regression`) correspond to different CI pipelines; see [`../regression/README.md`](../regression/README.md) for the full comparison table.

## Adding tests here

1. Confirm the new test touches the full simulation pipeline (not just a per-profile golden check).
2. Add `@pytest.mark.e2e` to the test function.
3. Keep cohort size modest (p ≤ 100 typically) — e2e tier is already the slowest tier in CI.
4. If the new test asserts byte-level fidelity against a committed golden, add a corresponding fixture-regeneration CLI incantation to the test docstring so a future contributor can refresh it after an intentional template change.

Japanese: [`README.ja.md`](README.ja.md).
