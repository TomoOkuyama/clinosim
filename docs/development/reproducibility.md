# Reproducibility

clinosim guarantees that the **same version and the same options give the
same data**: byte-identical output for a given clinosim version and
`(seed, config, country, start, end, population)` tuple. Another version,
a patch release included, may give other data
([versioning](../getting-started/versioning.md)). Wall-clock / git-dependent metadata (`fhir_r4/manifest.json`,
`fhir_r4/_generator_metadata.json`, `cif/metadata.json`, narrative-pass
`manifest.json`) is expected to differ, everything else must match.

## Verify at any time

```bash
bash scripts/reproduce.sh
```

The script runs `clinosim simulate --format fhir` twice per locale
(US + JP by default; JP with `--allow-legacy`, so the script also runs
without the JP-CLINS package; the nightly workflow fetches the package, so
there JP runs on the released code path) to two isolated temp directories, sha256s every
NDJSON + CIF JSON, and diffs the hash lists. Exit 0 = byte-identical,
exit 1 = determinism regression with the offending file(s) listed.

## Environment overrides

| Variable | Default |
|---|---|
| `CLINOSIM_REPRO_COUNTRIES` | `US JP` |
| `CLINOSIM_REPRO_POPULATION` | `50` |
| `CLINOSIM_REPRO_SEED` | `42` |
| `CLINOSIM_REPRO_START` | `2026-01-01` |
| `CLINOSIM_REPRO_END` | `2026-03-31` |
| `CLINOSIM_REPRO_KEEP_OUTPUT` | (unset) — set to keep temp dirs on success |

## CI enforcement

- On every push to master and every PR,
  [`tests/integration/test_full_reproducibility.py`](https://github.com/TomoOkuyama/clinosim/blob/master/tests/integration/test_full_reproducibility.py)
  runs `scripts/reproduce.sh` inside the integration job of
  [`.github/workflows/ci.yml`](https://github.com/TomoOkuyama/clinosim/blob/master/.github/workflows/ci.yml),
  so a determinism regression trips the merge gate before code lands.
- The dedicated `reproducibility` job in
  [`.github/workflows/nightly.yml`](https://github.com/TomoOkuyama/clinosim/blob/master/.github/workflows/nightly.yml)
  runs the script daily (and on `workflow_dispatch`, e.g. before a
  release cut).

## Underlying invariants

Per AD-16 ([design principles](../architecture/design-principles.md)):

- Every module derives a sub-seed from a master seed; no
  `random.random()` or global RNG state.
- `--seed` is an integer in `[0, 4294967295]` (`0` to `2**32 - 1`) in every command, and the `seed` of a dataset manifest follows the same range. Derived sub-seeds fold the seed into `[0, 2**32)`, so two seeds that differ by a multiple of `2**32` would share their derived streams; an out-of-range value is a usage error.
- Determinism means the same options (seed, population, dates,
  country, knobs) give byte-identical output on any machine (AD-74; the
  per-order lab RNG isolation of AD-59 is retired). A change
  to code, YAML or options may change the data of other patients; its
  pull request states which outputs moved and why. A refactor-only
  change shows a byte-diff of 0.
- Any commit that touches a seeded code path must be verified via
  `bash scripts/reproduce.sh` before it merges. This checks that the same
  options still give the same bytes; it does not require other outputs to
  stay as they were.

## Cross-platform byte-identity

The above invariants get you byte-identical output **within the same
CPU architecture** (two Mac ARM runs match; two x86 Linux runs match).
Cross-architecture identity requires an extra guarantee: the
transcendental functions used inside sampling algorithms must round
identically on every platform. `numpy.random.Generator.beta` /
`.normal` / `.exponential` reach the platform `libm` for
`log` / `exp` / `pow` / `cos`, and IEEE 754 mandates correct rounding
only for basic arithmetic + `sqrt` — not for transcendentals. Apple
Silicon and glibc `libm` differ at the last few ULP, and any single
drift shifts the numpy RNG cursor for every subsequent draw.

clinosim ships `clinosim.determinism` — a bit-reproducible
drop-in for those three variates on top of two primitives that ARE
bit-identical everywhere:

- `rng.random()` (pure integer arithmetic in numpy PCG64)
- `mpmath.{log, exp, cos}` at 128-bit precision (pure Python integer
  arithmetic)

A tiny proxy wraps every `np.random.default_rng(seed)` at the simulator
entry points; downstream call sites keep the same `rng.beta(...)`
API. **No user action is required** — the module is on by default.

Verified against a fresh regen on Mac ARM (macOS 26, Python 3.12.7,
numpy 2.5.1, mpmath 1.3.0) vs an H100 x86 Ubuntu host (Python 3.12.3,
numpy 2.5.2, mpmath 1.4.1): US p=100 s=42 → 24/24 files identical, US
p=500 s=42 → 25/25 files identical.

## When determinism breaks

If `scripts/reproduce.sh` reports a regression:

1. Read the diff — it names the offending file(s) with `+/-` sha256 lines.
2. Diff the two temp outputs directly to see the actual content
   difference (`export CLINOSIM_REPRO_KEEP_OUTPUT=1` and re-run).
3. The most common cause is Python's builtin `hash()` on a string
   (salted by `PYTHONHASHSEED`) — replace with
   `hashlib.sha256(...).hexdigest()`.

The determinism rules for new code are in the
[determinism and RNG specification](../design-guides/determinism-and-rng-spec.md).
