# `tests/regression/` — patient-profile golden regression suite

Opt-in pytest tier that verifies byte-level fidelity of per-profile golden snapshots. Runs on demand (`pytest tests/regression -m regression`) and on every pull request (the `Fast tests` job of `.github/workflows/ci.yml`); **not** part of the default `pytest` sweep, because the suite reads full generated cohorts into memory per profile: `conftest.py` skips every test here unless the `-m` expression selects `regression`.

## Scope — what belongs here

- **Golden-file integrity**: every patient profile fixture under `tests/fixtures/patient_profiles/*.yaml` has per-document golden snapshots, `<profile_id>/<variant>/<document_id>.json` (`<variant>` is `template` or `llm-<tag>`, e.g. `llm-mock`; one file per document). The tests confirm `clinosim regenerate-goldens --profile <id>` output has the same documents with the same content as the committed goldens: a missing, an extra or a changed document fails, the failure names the golden file (`<profile>/<variant>/<document_id>.json`) and prints the `regenerate-goldens` command for that profile and variant. To review a golden diff, read the changed files: each is one document.
- **Comparison strictness**: `test_golden_comparison.py` pins the missing / extra / changed behaviour of the comparison itself; `test_profile_golden_integrity.py` pins the profile and golden-directory pairing.
- **Narrative regression**: `test_narrative_profiles.py` runs the narrative generator on the fixtures and diffs against the committed narrative snapshot.

## Not in scope — belongs in `tests/e2e/`

- Full-cohort simulation runs (`clinosim simulate --country US --population 100 ...` style).
- Cross-cohort invariants (R-/P-value distributions, aggregate medication-mix checks).
- Output-shape tests of a whole cohort (CIF, CSV and FHIR files).

The two directories are intentionally separate because the pytest markers (`regression` vs `e2e`) correspond to different CI pipelines:

| Marker | Default sweep? | CI job | Scope |
|---|---|---|---|
| `regression` | opt-in only | every pull request (`ci.yml` fast tests) | Patient-profile golden fidelity |
| `e2e` | not in the default unit sweep | the fast files on every pull request, the slow files nightly (`nightly.yml`) | Full-cohort simulation integration |

See `AGENTS.md` → "Testing conventions" for the full marker inventory. See [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml) and [`.github/workflows/nightly.yml`](../../.github/workflows/nightly.yml) for which jobs run which tests.

## Adding tests here

1. Confirm the new test anchors on a patient profile fixture (not a broader cohort).
2. Add `@pytest.mark.regression` to the test function.
3. Make sure `pytest -m regression -k <new_test> -q` runs cleanly after `regenerate-goldens` is up to date.

If the new test is cohort-wide, place it under `tests/e2e/` instead.

Japanese: [`README.ja.md`](README.ja.md).
