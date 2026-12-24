# Incremental generation: `--save-state HOME`

`clinosim simulate --save-state HOME` saves the engine state of a run in a dataset home, next to the outputs of that run. Resuming from a saved state is not available yet in this release step: the state is saved now, for the resume step that follows.

## What it writes

```
HOME/
  state/                 the saved state (checkpoint.json, core.pkl.gz, queue.pkl.gz, patients.sqlite)
  state.prev/            the state the last replacement set aside
  deltas/<end date>/     the outputs of the run (cif/, fhir_r4/, ...), for example deltas/2025-03-31/
```

Without `-o`, the outputs go to `HOME/deltas/<end date>/`, where the end date is the `--end` of the run. With `-o`, they go there and only the state goes to `HOME`. The outputs are byte-identical to those of the same run without `--save-state`, except for the fields that hold a wall-clock time.

## How the state is replaced

The state is written to `HOME/state.new/` while the run is in progress. Only after the narrative pass and every export have finished is `HOME/state.new/` renamed to `HOME/state/`, and the state it replaces is kept as `HOME/state.prev/`. A run that fails leaves `HOME/state/` as it was; the next run with the same HOME clears the leftover `HOME/state.new/` first.

A first run refuses a HOME that already holds `HOME/state/` ("HOME already holds a saved state; choose another HOME").

## Which versions can use a state

A saved state is valid for the clinosim version and commit that wrote it, and only for them. The checkpoint records both, and a state written by another version or commit is refused rather than read. The commit is compared only when the source commit is known on both sides: a clinosim installed without git (for example from a wheel) records no commit, and then only the version is compared.

## Trust

The state is a pickle. Load only a state you produced yourself. A pickle can run code when it is read, so never load a state from someone else. The content hashes recorded in the checkpoint are checked before the pickle is read, and a state that does not match them is refused.

These hashes are an integrity check (they catch a damaged or half-copied file), not authentication. `checkpoint.json` itself is not signed, so anyone who can write to HOME can replace the state files and the hashes together, and the replaced state passes the check. The protection is that only you can write to HOME, not the hashes.

## Combining options

`--save-state` cannot be combined with `--cache-dir`: the command stops with an error naming both options.

## State size

(The size of a saved state is stated here once it has been measured.)
