# Canonical Patient Profile Fixture Library (AD-66)

Deterministic patient scenario fixtures used by the narrative regression suite
(`tests/regression/test_narrative_profiles.py`). Each profile ships as:

- `<profile_id>.yaml` — input (PatientProfile schema; see
  `clinosim/types/config.py:PatientProfile`)
- `<profile_id>.llm-expectations.yaml` — semantic expectations for LLM output
- `<profile_id>/template/<document_id>.json` — expected template narrative
  output at seed 42, **one file per document**
- `<profile_id>/llm-mock/<document_id>.json` — expected `narrate --provider
  mock` output, one file per document (an LLM variant is `llm-<tag>`)

A document id (`doc-<encounter>-<hash>-NN[-shift]`) is the file name, and
each file is `json.dumps(payload, indent=2, ensure_ascii=False,
sort_keys=True)` plus a trailing newline. Because a document is the unit of
change, a pull request that moves one note rewrites one file, and two pull
requests conflict only when they move the same document.

A golden holds no name that belongs to a terminology owner (the Ministry's Japanese
ICD-10 names, the WHO ICD-10 titles, the procedure master names): such a name is
stored as `{system:code}` (for example `{icd-10-mhlw:A04.7}`). `clinosim regenerate-goldens`
writes the tokens and the regression suite applies the same step to the generated
output before comparing (`clinosim/simulator/golden_tokens.py`), so both need the
owners' files that `clinosim terminology fetch --country jp` installs.

This library is a deterministic baseline against which the narrative output (template and LLM) is regression-tested.

## Profiles (6)

| Profile ID | Disease | Severity | Archetype | Country |
|---|---|---|---|---|
| `jp_inpatient_bacterial_pneumonia` | bacterial_pneumonia | moderate | smooth_recovery | JP |
| `us_inpatient_acute_mi` | acute_mi | severe | plateau | US |
| `jp_icu_sepsis_hai_clabsi` | sepsis (+HAI) | severe | dip_then_recovery | JP |
| `us_inpatient_diabetic_ketoacidosis` | diabetic_ketoacidosis | severe | smooth_recovery | US |
| `jp_inpatient_copd_exacerbation` | copd_exacerbation | moderate | dip_then_recovery | JP |
| `us_inpatient_hemorrhagic_stroke` | hemorrhagic_stroke | severe | dip_then_recovery | US |

## Naming convention

`<country>_<encounter_type>_<condition_slug>.yaml`
- `country`: `us` / `jp`
- `encounter_type`: `inpatient` / `icu` today; `ed` and `outpatient` profiles do not exist yet
- `condition_slug`: disease_id verbatim

## Adding a new profile

1. Copy the closest existing `<profile>.yaml`, edit fields
2. Ensure `profile_id` matches the new filename stem (loader raises otherwise)
3. Verify `disease_id` exists in `clinosim/modules/disease/reference_data/` and the chosen `archetype` exists in that disease's `course_archetypes`
4. Generate the initial golden:
   ```bash
   clinosim regenerate-goldens --profile <new_profile_id>
   clinosim regenerate-goldens --profile <new_profile_id> --provider mock
   ```
5. Manually review the files under `<new_profile_id>/template/` — do they look right?
6. Commit the YAML and the golden directories together (see AD-66 rule 1: YAML changes must ship with golden regeneration)
7. Run the regression suite to verify:
   ```bash
   pytest -m regression -k <new_profile_id> -q
   ```

## Regenerating goldens after intentional narrative changes

When you intentionally change template narrative logic (e.g., add a new
section to the H&P template), the goldens will diff. Workflow:

1. Make the narrative change
2. Regenerate the goldens: `clinosim regenerate-goldens --all` (template) and
   `clinosim regenerate-goldens --all --provider mock` (llm-mock). A regeneration
   rewrites only the files whose content changed, adds the files of new
   documents and deletes the files of documents that are no longer produced
   (`--profile <name>` and `--provider` limit it to one profile and one variant)
3. `git status --short tests/fixtures/patient_profiles` and
   `git diff tests/fixtures/patient_profiles` — inspect the diff: each changed
   file is one document of one profile and variant
4. **Unexpected diff = regression suspicion**. Revert or fix the implementation.
5. **Expected diff** = commit YAML + golden together in the same PR.

If a rebase conflicts in a golden file, another PR moved the same document:
take the base branch's version of the conflicting files, finish the rebase,
and rerun `regenerate-goldens` for that profile and variant. Do not merge the
JSON by hand.

See `AGENTS.md` ("Canonical patient profile goldens (AD-66)", rules 1-3) for the canonical policy.

## Regression suite invocation

```bash
# Run all profile regressions
pytest -m regression -q

# Run a single profile
pytest -m regression -k jp_inpatient_bacterial_pneumonia -q

# Verbose diff output on failure
pytest -m regression -q -s
```

The regression suite is opt-in via marker; the default `pytest` run does not
execute it (LLM cost + subprocess latency budget considerations).

## Related

- Design record (archived): `docs/history/specs-archive/2026-07-03-tier1-3-alpha-min-2c-fixture-library-design.md`
- ADR: AD-66 in [`docs/architecture/`](../../../docs/architecture/README.md)
- Rules: `AGENTS.md` ("Canonical patient profile goldens (AD-66)")

Japanese: [`README.ja.md`](README.ja.md).
