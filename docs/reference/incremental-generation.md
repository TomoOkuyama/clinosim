# Incremental generation: `--save-state HOME` and `--resume HOME`

`clinosim simulate --save-state HOME` saves the engine state of a run in a dataset home, next to the outputs of that run. `clinosim simulate --resume HOME` continues that run from the day after its saved end.

## What it writes

```
HOME/
  state/                 the saved state (checkpoint.json, core.pkl.gz, queue.pkl.gz, patients.sqlite)
  state.prev/            the state the last replacement set aside
  deltas/<end date>/     the outputs of the run (cif/, fhir_r4/, ...), for example deltas/2025-03-31/
```

Without `-o`, the outputs go to `HOME/deltas/<end date>/`, where the end date is the `--end` of the run. With `-o`, they go there and only the state goes to `HOME`. The outputs are byte-identical to those of the same run without `--save-state`, except for the fields that hold a wall-clock time.

## Resuming

```
clinosim simulate --resume HOME --end 2025-12-31
```

The run continues from 00:00:00 of the day after the saved end (the first run's `--end`, or the end of the last resume) to `--end`. Patients, hospital state, queued events and the random number streams are restored from `HOME/state/`, so the result is the same as one run over the whole period: the `cif/` and `fhir_r4/` files of a first run to 2024-12-31 resumed to 2025-12-31 equal those of a single run from the first start to 2025-12-31, apart from the fields that hold a wall-clock time. This holds for a saved end that is not a month end, for one inside an open inpatient stay or a pregnancy, and for a chain of several resumes.

- Options that you do not give come from the saved state: `--seed`, `--country`, `-p`, `--format` and `--jp-insurance`. An option that you give and that differs from the saved one (including `--start` and a `--format` list that differs) is refused with a message naming both values. `--resume` cannot be combined with `--save-state` or `--cache-dir`.
- Pass the same `--hospital-config` as the first run: the state records only its hash, not its path, so a resume without it (or with another file) is refused.
- `--end` defaults to yesterday. An `--end` equal to the saved end has nothing to do: the command says so and exits 0, and changes nothing. This is decided before the version and terminology checks, so a state from another version also answers "nothing to do" for an `--end` equal to its saved end. An `--end` before the saved end is refused.
- The window start stays the first run's start; only the end moves.
- A state written by another clinosim version or commit, or with another terminology identity, is refused (see [Which versions can use a state](#which-versions-can-use-a-state)), and so is a state that cannot be restored; nothing is written in that case.
- The outputs go to `HOME/deltas/<end>/` (or `-o`). For now they are a **full** output: the whole period from the first start to the new end, not only what is new. A delta output that holds only the new records comes in a later release.
- The new state is written to `HOME/state.new/` and renamed over `HOME/state/` only after every output has been written, as described in [How the state is replaced](#how-the-state-is-replaced). The previous state stays in `HOME/state.prev/`, and the end dates of the earlier runs are kept in the checkpoint's `end_chain`.

## How the state is replaced

The state is written to `HOME/state.new/` while the run is in progress. Only after the narrative pass and every export have finished is `HOME/state.new/` renamed to `HOME/state/`, and the state it replaces is kept as `HOME/state.prev/`. A run that fails leaves `HOME/state/` as it was; the next run with the same HOME clears the leftover `HOME/state.new/` first.

The replacement is two renames (`HOME/state/` to `HOME/state.prev/`, then `HOME/state.new/` to `HOME/state/`). If the process is killed between them, `HOME/state.prev/` exists but `HOME/state/` does not, and the next resume says that HOME holds no saved state. To recover, rename `HOME/state.prev/` back to `HOME/state/`.

## Running more than once, and disk use

Do not start two runs (`--save-state` or `--resume`) on one HOME at the same time. There is no lock yet: the second run deletes the first run's `HOME/state.new/`, the first run then fails when it replaces the state, and both write into the same `HOME/deltas/<end>/`. A lock comes in a later release.

Each resume writes a full output of the whole period into `HOME/deltas/<end>/`, so the disk use grows with every resume. Older `HOME/deltas/<date>/` directories can be deleted safely: the state does not refer to them. `HOME/state.prev/` keeps one extra copy of the state.

A first run refuses a HOME that already holds `HOME/state/` ("HOME already holds a saved state; choose another HOME"); to continue it, use `--resume`.

## Which versions can use a state

A saved state is valid for the clinosim version and commit that wrote it, and only for them. The checkpoint records both, and a state written by another version or commit is refused rather than read. The commit is compared only when the source commit is known on both sides: a clinosim installed without git (for example from a wheel) records no commit, and then only the version is compared.

## Trust

The state is a pickle. Load only a state you produced yourself. A pickle can run code when it is read, so never load a state from someone else. The content hashes recorded in the checkpoint are checked before the pickle is read, and a state that does not match them is refused.

These hashes are an integrity check (they catch a damaged or half-copied file), not authentication. `checkpoint.json` itself is not signed, so anyone who can write to HOME can replace the state files and the hashes together, and the replaced state passes the check. The protection is that only you can write to HOME, not the hashes.

## Combining options

`--save-state` cannot be combined with `--cache-dir`, and `--resume` cannot be combined with `--save-state` or `--cache-dir`: the command stops with an error naming both options.

## State size

Measured on one US run per population: seed 42, `--start 2025-01-01 --end 2025-12-31`, `--format cif fhir-r4`, on an AWS r7iz.4xlarge (16 vCPU, 128 GB; generation uses one core), with the code that introduced `--save-state`.

| People | Patient records | Saved state | Time to save | Run time, without / with `--save-state` | Peak memory, without / with | Time to load | Peak memory to load | All outputs |
|---|---|---|---|---|---|---|---|---|
| 1,000 | 3,398 | 5.8 MiB | 1.2 s | 1 min 40 s / 1 min 40 s | 0.40 / 0.40 GiB | 4.5 s | 0.18 GiB | 0.44 GiB |
| 10,000 | 36,740 | 61 MiB | 15 s | 16 min 11 s / 16 min 40 s | 2.1 / 2.2 GiB | 14 s | 1.0 GiB | 5.1 GiB |
| 100,000 | 366,609 | 600 MiB | 154 s | not measured / 3 h 12 min | not measured / 17.3 GiB | 112 s | 9.5 GiB | 50.1 GiB |

The saved state is about 1 % of the run's outputs and grows in proportion to the number of patient records. Saving it adds about 1.5 % to the run time and does not raise the peak memory measurably, because the peak comes from the output pass, not from the save. From 10,000 people up, loading takes about as long as saving (4.5 s against 1.2 s at 1,000 people, where fixed start-up dominates), and it needs about half the peak memory of the run. The 100,000-person run without `--save-state` was not measured; at 10,000 people the two runs differ by 30 seconds, 15 of them the save.
