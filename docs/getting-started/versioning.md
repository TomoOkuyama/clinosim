# Versioning & releases

clinosim's SemVer scoping anchors on **CIF ↔ narrative-CIF consistency**,
not the generic SemVer spec's module boundary. The canonical rules live
in [`CHANGELOG.md`](../development/changelog.md) ("Versioning policy
(from v0.4.0 onward)" at the top of that file); in short:

- **MAJOR** — Python-API breaks (import paths, public function
  signatures, CLI option removals that break scripted users).
- **MINOR** — a change that breaks CIF ↔ narrative-CIF consistency
  (CIF schema change, narrative-CIF drift, new resource type that
  carries structural fields through CIF). May change output byte-
  for-byte even at the same seed.
- **PATCH** — a change that preserves CIF ↔ narrative-CIF consistency,
  including FHIR-emit-only fixes, locale display corrections, and
  data-quality corrections that touch neither CIF nor narrative-CIF
  structural fields.

See `CHANGELOG.md` for the full policy and the per-release reasoning.

## What a release means for your data

If you train, evaluate or test on clinosim output, the version number tells you what may have moved. The rules above, read for a data consumer:

| Release | What can change in the data you already have | What to do |
|---|---|---|
| **PATCH** (for example 0.7.4 to 0.7.5) | FHIR content: emit fixes, display and locale corrections, data-quality corrections that touch neither the CIF structure nor the narrative structural fields. The CIF record shape and the CIF-narrative consistency are kept. The same options can still give different records, because a fix may move any patient. | Rebuild the datasets you depend on; re-run checks on the codes and fields you use. |
| **MINOR** (for example 0.7 to 0.8) | The CIF: a schema change, narrative-CIF drift, a new resource type that carries structural fields through the CIF. Output may differ byte-for-byte at the same seed. A change of the CIF shape that could break a reader also changes `cif_schema_version`. | Read the changelog for the CIF and resource changes; do not mix files built by different MINOR versions in one dataset. |
| **MAJOR** | The Python API and the CLI, not the data as such. | Check your scripts. |

In every case, "same data" means the same version and the same options ([Using the data](../reference/using-the-data.md#determinism-what-the-same-data-means)); pin the exact version (including PATCH) and the narrative version in your experiment record. Release files (the sdist and the wheel) are named after the tag.

## Cutting a release

Version lives in exactly one place: `clinosim/__init__.py::__version__`.
`pyproject.toml` reads it dynamically (`[tool.hatch.version]`), so PyPI
metadata, `pip show clinosim`, and `import clinosim; print(clinosim.__version__)`
never drift.

```bash
# 1. Bump the version and update the changelog
$EDITOR clinosim/__init__.py       # e.g. __version__ = "0.3.0"
$EDITOR CHANGELOG.md               # move [Unreleased] entries under [0.3.0] - YYYY-MM-DD

# 2. Commit on a branch and merge it through a pull request
#    (master accepts no direct push)
git switch -c release/v0.3.0
git add clinosim/__init__.py CHANGELOG.md
git commit --signoff -m "release: v0.3.0"
git push -u origin release/v0.3.0      # open the pull request, wait for CI, merge

# 3. Tag the merged commit
git switch master && git pull --ff-only
git tag -a v0.3.0 -m "clinosim v0.3.0"
git push origin v0.3.0

# 4. The release workflow fires automatically:
#    - builds sdist + wheel
#    - twine-checks metadata
#    - creates a GitHub Release with wheel + sdist (no dataset files)
#    - publishes wheel + sdist to PyPI (Trusted Publishing / OIDC)
```

The workflow refuses a tag that does not match `clinosim.__version__`, and the release notes are extracted automatically from `CHANGELOG.md`. The checks to run before a tag are in the [release checklist](../development/release-checklist.md); the one-time PyPI setup is in [Publishing to PyPI](../development/publishing-to-pypi.md).

## Changelog

Full history: [Changelog](../development/changelog.md).
