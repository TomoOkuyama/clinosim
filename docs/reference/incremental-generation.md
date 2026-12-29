# Incremental generation: `--save-state HOME` and `--resume HOME`

`clinosim simulate --save-state HOME` saves the engine state of a run in a dataset home, next to the outputs of that run. `clinosim simulate --resume HOME` continues that run from the day after its saved end.

## What it writes

```
HOME/
  state/                 the saved state (checkpoint.json, state.sqlite, ledger.sqlite)
  state.prev/            the state the last replacement set aside
  deltas/<end date>/     the outputs of the run (cif/, fhir_r4/, ...), for example deltas/2025-03-31/
  deltas/latest          a symbolic link to the newest delta
  loaded.json            the newest delta each FHIR server has loaded (written by clinosim load)
  lock                   locked while a run or a load works on the home
```

Without `-o`, the outputs go to `HOME/deltas/<end date>/`, where the end date is the `--end` of the run. With `-o`, they go there and only the state goes to `HOME`. The outputs of the first run (`--save-state`) are the full output and byte-identical to those of the same run without `--save-state`, except for the fields that hold a wall-clock time. The first run also writes `HOME/state/ledger.sqlite`, which records, per patient, a hash of every FHIR resource and every CIF record it wrote, and what each patient adds to the cohort summary and the run totals; a resume compares its output with that ledger to decide what is new, changed or gone. A state saved without a ledger is refused by `--resume` before anything is written.

## Resuming

```
clinosim simulate --resume HOME --end 2025-12-31
```

The run continues from 00:00:00 of the day after the saved end (the first run's `--end`, or the end of the last resume) to `--end`. Patients, hospital state, queued events and the random number streams are restored from `HOME/state/`, so the result is the same as one run over the whole period: the first run's output with the deltas of its resumes applied in order (see [What a resume writes](#what-a-resume-writes)) equals the output of a single run from the first start to the last end, apart from the fields that hold a wall-clock time. This holds for a saved end that is not a month end, for one inside an open inpatient stay or a pregnancy, and for a chain of several resumes.

- Options that you do not give come from the saved state: `--seed`, `--country`, `-p`, `--format` and `--jp-insurance`. An option that you give and that differs from the saved one (including `--start` and a `--format` list that differs) is refused with a message naming both values. `--resume` cannot be combined with `--save-state` or `--cache-dir`.
- Pass the same `--hospital-config` as the first run: the state records only its hash, not its path, so a resume without it (or with another file) is refused.
- `--end` defaults to yesterday. An `--end` equal to the saved end has nothing to do: the command says so and exits 0, and changes nothing. This is decided before the version and terminology checks, so a state from another version also answers "nothing to do" for an `--end` equal to its saved end. An `--end` before the saved end is refused.
- The window start stays the first run's start; only the end moves.
- A state written by another clinosim version or commit, or with another terminology identity, is refused (see [Which versions can use a state](#which-versions-can-use-a-state)), and so is a state that cannot be restored; nothing is written in that case.
- The output is a delta, not the whole period: it goes to `HOME/deltas/<end>/` (or `-o`, which must be an empty or new directory) and holds only what differs from the previous run.
- The new state is written to `HOME/state.new/` and renamed over `HOME/state/` only after every output has been written, as described in [How the state is replaced](#how-the-state-is-replaced). The previous state stays in `HOME/state.prev/`, and the end dates of the earlier runs are kept in the checkpoint's `end_chain`.

## What a resume writes

A resume generates the whole-period output of the affected patients (see [Which patients a resume recomputes](#which-patients-a-resume-recomputes)) in a working directory inside HOME (`HOME/work-*`), compares it with the ledger of the previous run, writes only the differences into `HOME/deltas/<end>/`, replaces the ledger and removes the working directory, also when the run fails. Nothing reaches the output directory until every writer has finished. If moving the delta into the output or replacing the state fails, the files this run had already moved are removed again, so the same command can be repeated. A run that is killed (rather than failing) can leave its `HOME/work-*` directory behind; the next resume that passes all its checks deletes every `HOME/work-*` directory directly under HOME before it starts. A resume that is refused deletes nothing. An output directory that holds files from a failed earlier run is refused with a message naming the directories to delete.

Only the formats `cif`, `csv` and `fhir-r4` have a delta. `--save-state` and `--resume` refuse any other `--format` (for example one registered by a third-party adapter) with exit status 2, naming the format and the supported ones, before anything is generated or written.

```
HOME/deltas/<end>/
  fhir_r4/<Type>.ndjson            the new and changed resources of that type (a type with none has no file)
  fhir_r4/_deleted.ndjson          one {"resourceType": ..., "id": ...} per resource that is no longer exported (no file when there is none)
  fhir_r4/manifest.json            the usual manifest, listing only the files of the delta, plus "incremental"
  fhir_r4/_generator_metadata.json
  catalog/codes-used.ndjson        the used-codes catalog of the resources in the delta only
  cif/structural/patients/<record>.json     the new and changed records
  cif/structural/_deleted_records.txt       one record key per line, for the records that are gone (no file when there is none)
  cif/narratives/<version>/documents/<encounter>/   the narrative documents of those records
  cif/metadata.json, cif/hospital.json, cif/narratives/current_version.txt, cif/narratives/<version>/manifest.json   as of the new end
  summary/cohort-summary.json      the cohort summary of the whole dataset as of the new end
  cif/recompute.json               how many patients were recomputed, and why; how many records were written again
  csv/<table>.csv                  the rows of the new and changed records (every table, with its header)
  csv/_replaced_records.csv        record_id column: the changed and deleted records
```

"Changed" means the content differs from the previous run, so the delta also holds earlier resources whose status or text changed because time moved on (an encounter that was open and is now finished, a plan that is now completed). The hash ignores `meta.lastUpdated` and any wall-clock field. The manifest gets the counts:

```json
"incremental": {"base_end": "2025-02-28", "end": "2025-03-31", "new": 1585, "changed": 60, "deleted": 206,
                "recompute": {"mode": "affected", "recomputed": 60, "total_patients": 78, "affected": {...}}}
```

Records are decided the same way: a CIF record counts as changed when its structural file, its narrative documents or its CSV rows differ. The CSV tables carry a `record_id` column (the key of the CIF record, the file name of `cif/structural/patients/<record>.json`) so that rows can be matched to records.

### Applying a delta

To bring a copy of an earlier output up to date, apply the deltas in the order of their end dates (a consumer that skips one cannot apply the later ones). For each delta:

1. FHIR: for each `fhir_r4/<Type>.ndjson` of the delta, replace the resource with the same `(resourceType, id)` or add it; then remove every resource named in `fhir_r4/_deleted.ndjson`.
2. CIF: for each file in `cif/structural/patients/`, replace or add the record of the same name. For a changed record, its new narrative directories replace the old ones whole: delete the directory of each encounter id the old record referred to, then copy the new directories; an old directory is deleted only when no remaining record that did not change refers to it. For each key in `cif/structural/_deleted_records.txt`, delete the record file and the narrative directories it referred to, but only those that no remaining record refers to: the directories of a companion vaccination or ED-bridge encounter can be shared by two records of one patient. Take `metadata.json`, `hospital.json`, `narratives/current_version.txt` and the narrative manifest from the delta, and `summary/cohort-summary.json`.
3. CSV: for each table, drop the rows whose `record_id` is listed in `csv/_replaced_records.csv`, then append the rows of the delta table.

The narrative directories a record refers to are named by the `encounter_id` of each entry of its `documents` plus the `encounter_id` of its first encounter. The tests apply the deltas this way and compare the result with a single run (`tests/support/outputs.py`, `apply_delta`).

### LLM narratives after a resume

A resume writes template narratives only. If you made LLM narratives for your dataset with `clinosim narrate`, applying a delta undoes part of that without a message: `cif/narratives/current_version.txt` points to `template` again, the changed records lose their documents in the LLM version, and their FHIR resources in the delta hold template text. After applying the deltas, run `narrate` again on the whole dataset and export it, with your provider and version name:

```bash
clinosim narrate --cif-dir DATASET/cif --provider ollama --version-id ollama --set-current
clinosim export-fhir --cif-dir DATASET/cif
```

Do not narrate the delta alone: a note draws on the patient's other encounters, and the delta holds the changed records only. With the prompt cache of the LLM configuration (`cache` in `config/llm_service.yaml`), unchanged prompts are not sent to the model again, as long as the cache is large enough for the dataset (`max_entries`) and you run the command from the same working directory.

### What deletions are

A resource is deleted when the new run no longer exports its id. Deletions used to be common because the vaccine history was drawn again from the patient's latest record at every resume; since the history no longer depends on the end date of the run (#5163) a resume deletes nothing in the measurements below: every one of the four resumes of [Delta size](#delta-size), and every step of the release check (US and JP, 60 to 1,000 people, a day, a year end and three months added), reported 0 deleted resources and 0 deleted records. A deletion is still possible in principle — a stay or an order that a recomputed patient no longer has — so a consumer must still apply `deleted.ndjson`.

## Which patients a resume recomputes

A resume recomputes only the affected patients, and of those it writes only the [records whose output can have changed](#which-records-a-resume-writes). A patient is affected when:

1. anything the state holds about the patient changed while the new days were simulated (the person, a record, a profile, the visit times of a day or the newborn screening entry). A digest of each patient's data is taken before and after those days, so no step of the simulation has to report what it changed;
2. the patient's next change date is on or before the new end. Every run stores in the ledger, per patient, the first later end date at which the output differs with no new event (a stay that ends, a supply that runs out, a coverage that expires, a dose that falls due, a birthday);
3. the ledger holds no such date for the patient.

The other patients' records are not finished or exported again. The state (`state.sqlite`) has a row per person, per patient record and per day of queued events. A resume reads the rows it needs: a person and their records when an event of theirs falls in the added days or their output is recomputed, and the events up to the new end. It copies the file and writes only the rows that changed. A resume that begins a new month reads every person, because that month's events are drawn for the whole population. On some days most or all patients are affected: the first resume into a new year (every adult gets the year's history entry), and 1 January (US) or 1 April (JP), when insurance coverage changes status.

`--full-recompute` recomputes everybody. It writes the same delta and the same state, and it additionally reports every patient whose output changed although the patient was not in the affected set; such a patient is a defect in the rule above. It costs about as much as a run that exports the whole period, so run it from time to time (for example weekly) rather than daily. The one other difference: only a full recompute deletes a resource that belongs to no patient (an organization, a practitioner) once nothing refers to it any more.

`cif/recompute.json` of a delta (copied into `incremental.recompute` of the FHIR manifest) records the run:

```json
{"mode": "affected", "recomputed": 3, "total_patients": 78, "affected": {"state_changed": 1, "next_change_date": 2, "no_next_change_date": 0}, "written_records": 5, "total_records": 412}
```

With `--full-recompute`, `mode` is `full`, `affected` counts what the rule would have selected, and `changed_outside_affected` lists the patient ids the rule missed (normally empty).

## Which records a resume writes

The narrative, the CSV rows and the FHIR resources of a record follow from its own CIF record, from the end date and from what they take of the patient's other records: the renewal that closes a prescription, the day a condition was first recorded, the advance directives, the record that carries the family history, and the earlier records the notes read. The ledger holds a digest of these inputs for every record. A resume writes a record again when

1. its inputs differ from the stored ones, or it is new;
2. its own next change date is on or before the new end, or the ledger holds none.

Every other record of a recomputed patient keeps the output it had. A visit that had ended by the saved end date is final, so its record is not even built again: the ledger keeps the few values of it that the patient's other records read, and the resume uses those. Only a record that something was still missing from at the saved end (an open stay, a result that came later) or whose patient reads differently now (a death) is built and compared.

A resource that several records build (an allergy, a problem-list entry, a coverage) is written at the earliest of them, and the ledger names that record, so a later record that is written again leaves it alone. When a record that is written again no longer builds such a resource, the remaining records of that patient are written too, because another of them may hold it.

On the day an insurance plan year ends, the status of the coverage changes and nothing else of the visit it was written with. The ledger keeps that date apart, and a resume then writes the patient's `Coverage` and `Patient` again and leaves the record as it was.

## What a resume costs

A resume simulates only the new days and writes only the records above. It reads the persons and records it works with and passes over all records of every affected patient, so its cost grows with the length of the saved run, though much more slowly than that of a full run.

Measured on 2026-12-29 on a laptop (one run of each, and a repeated run can differ by some seconds, so read the shape rather than the exact figures). US, 300 patients, `--seed 7`, `--format fhir-r4`, every base ending on 2024-12-31:

- a base of two years takes 38 s; resuming it by 1 January takes 6 s, by one more day 4 s, and by the whole year 36 s
- a base of three years takes 61 s; the same resumes take 7 s, 4 s and 35 s
- a base of six years takes 139 s; the same resumes take 10 s, 5 s and 40 s

On 1 January every adult's history gets the year's entry and the insurance plan year rolls over, so nearly every patient is recomputed. Of the 7,834 records of those patients in the six-year base, 4 are written, and the insurance of 264 others. On the day after, few patients are affected and the length of the base hardly matters; about 4 s of any resume is start-up.

Without a saved state, one run of six years takes 123 s and one of seven years 146 s, so the seventh year costs about 23 s there and 40 s as a resume. The difference is the pass over the older records, which is the part that grows with the base, the older records the new year changes (a prescription that a new one closes, for example), the comparison with the ledger and the start-up.

## How the state is replaced

The state is written to `HOME/state.new/` while the run is in progress. Only after the narrative pass and every export have finished is `HOME/state.new/` renamed to `HOME/state/`, and the state it replaces is kept as `HOME/state.prev/`. A run that fails leaves `HOME/state/` as it was; the next run with the same HOME clears the leftover `HOME/state.new/` first.

The replacement is two renames (`HOME/state/` to `HOME/state.prev/`, then `HOME/state.new/` to `HOME/state/`). If the process is killed between them, `HOME/state.prev/` exists but `HOME/state/` does not, and the next resume says that HOME holds no saved state. To recover, rename `HOME/state.prev/` back to `HOME/state/`.

## Loading the deltas into a FHIR server

```bash
clinosim load HOME/deltas/latest --server http://localhost:8080/fhir --delete-after-load
```

A run computes its delta against the state it last wrote, whether or not anything loaded the earlier ones. What a server has is recorded in `HOME/loaded.json`, one end date per server URL (without user name and password), when every upsert and delete of a delta succeeded. When you load a delta, `clinosim load` first loads, oldest first, every earlier delta the server does not have yet, so a day whose load failed is caught up by the next one. The first load of a home must therefore be able to reach the full output of the first run.

- A load that was interrupted is repeated whole; repeating it changes nothing on the server that already has it.
- A delta older than the one already loaded is refused (exit code 2), and so is a delta whose base the server does not have and `HOME/deltas/` no longer holds. Keep the deltas until they are loaded; `--delete-after-load` removes each one only after it is recorded.
- A delta that was already loaded and deleted is "nothing to do" (exit code 0).
- `--types` and `--dry-run` are not recorded. `--method import` loads one delta at a time: it refuses when more than one is pending.
- A delta written with `-o` is recorded when you load it itself; as the base of a later delta it must be in `HOME/deltas/<end date>/`.
- Each output of a home has `dataset.json` beside `fhir_r4/`, which names the home. A server address that changes is a new server to the ledger; edit the URL in `HOME/loaded.json` if it is the same server.

## Daily operation from cron

Create the home and load it once:

```bash
clinosim simulate --country US -p 1000 -s 42 --start 2025-01-01 --format fhir-r4 --save-state /srv/clinosim/home
clinosim load /srv/clinosim/home/deltas/latest --server http://localhost:8080/fhir --delete-after-load
```

Then run this script every day. It generates the days up to yesterday and loads them; once a week it also recomputes every patient as a check (see [Which patients a resume recomputes](#which-patients-a-resume-recomputes)):

```sh
#!/bin/sh
set -e
home=${CLINOSIM_HOME:-/srv/clinosim/home}
server=${FHIR_SERVER:-http://localhost:8080/fhir}
full=""
[ "$(date +%u)" = 7 ] && full="--full-recompute"
clinosim simulate --resume "$home" $full
clinosim load "$home/deltas/latest" --server "$server" --delete-after-load
```

A crontab line that runs it at 02:30 and keeps a log:

```
30 2 * * * /srv/clinosim/daily.sh >> /srv/clinosim/daily.log 2>&1
```

Cron has a short `PATH`: give the full path of `clinosim` or set `PATH` in the script. A server that needs a token takes `--bearer-token-env VAR`.

Exit codes: 0 means done or nothing to do (the home already ends yesterday; the latest delta is already loaded). Anything else is a failure and the last good state is kept: `simulate` exits 2 when it refuses (another run holds the lock, another version wrote the state); `load` exits 1 when a resource was not accepted and 2 when it refuses. A failed load needs no repair: the next successful one catches up.

## Running more than once, and disk use

Only one `simulate` or `load` works on a HOME at a time: a second one exits with code 2 and says so. The lock is an operating-system lock on `HOME/lock`, released when its process ends, so a killed run blocks nothing.

A delta is small (see [Delta size](#delta-size)), so the disk use grows slowly with every resume. During the run the working directory `HOME/work-*` holds the whole-period output of the recomputed patients (of everybody with `--full-recompute`), so HOME needs room for it; it is removed when the run ends. Older `HOME/deltas/<date>/` directories can be deleted safely as far as the state goes (it does not refer to them), but a consumer that follows the deltas needs all of them since the first run. `HOME/state.prev/` keeps one extra copy of the state. The ledger is read and written row by row, so the memory the comparison needs hardly depends on the number of resources written.

A first run refuses a HOME that already holds `HOME/state/` ("HOME already holds a saved state; choose another HOME"); to continue it, use `--resume`.

## Which versions can use a state

A saved state is valid for the clinosim version and commit that wrote it, and only for them. The checkpoint records both, and a state written by another version or commit is refused rather than read. The commit is compared only when the source commit is known on both sides: a clinosim installed without git (for example from a wheel) records no commit, and then only the version is compared.

The layout of the saved state has its own number, `schema` in `checkpoint.json`. A state with an older layout is refused with a message that says so; start again with `--save-state` on a new HOME.

## Trust

The state is a pickle. Load only a state you produced yourself. A pickle can run code when it is read, so never load a state from someone else. The content hashes recorded in the checkpoint are checked before the pickle is read, and a state that does not match them is refused. Every row of `state.sqlite` has a hash and the checkpoint records a digest of them all, so a damaged row is refused naming the person or the record. A resume checks a row's hash when it reads it, so damage in a row it has no use for is found by a later run that reads it; `--full-recompute` reads and checks every row before anything is written.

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

## Delta size

Measured with `scripts/measure_delta_size.py` on an EC2 r7iz.2xlarge (8 vCPU, 64 GiB memory; the script writes everything under a timestamped directory and deletes it at the end): `-p 1000`, seed 42, `--format fhir-r4 csv` (the `cif/` directory is always written), a first run over 2024-01-01 to 2024-12-31 (US 540.9 MB, JP 505.5 MB), then two independent resumes of a copy of that state, one to 2025-01-31 and one to 2025-12-31. "Full" is the first run's output with the delta applied.

| Country | Resume | Resources new / changed / deleted | Records new / changed / deleted | `fhir_r4/` delta of full | `cif/` delta of full | `csv/` delta of full |
|---|---|---|---|---|---|---|
| US | to 2025-01-31 | 28,305 / 2,445 / 0 | 328 / 248 / 0 | 51.9 of 460.2 MB (11.3 %) | 18.1 of 125.0 MB (14.5 %) | 2.3 of 16.0 MB (14.4 %) |
| US | to 2025-12-31 | 214,517 / 8,886 / 0 | 4,001 / 1,295 / 0 | 378.0 of 774.6 MB (48.8 %) | 154.1 of 226.6 MB (68.0 %) | 18.9 of 28.2 MB (67.0 %) |
| JP | to 2025-01-31 | 15,409 / 1,693 / 0 | 411 / 374 / 0 | 35.6 of 385.8 MB (9.2 %) | 25.6 of 144.3 MB (17.7 %) | 3.5 of 20.0 MB (17.4 %) |
| JP | to 2025-12-31 | 185,300 / 5,059 / 0 | 4,981 / 1,140 / 0 | 375.1 of 718.3 MB (52.2 %) | 182.8 of 280.1 MB (65.3 %) | 24.2 of 37.8 MB (64.2 %) |

A month costs about a tenth of the full output and a year about half of it, in every format: the delta is the patients the new days touched, and the rest of the dataset is not rewritten. An existing record changes only when the new days changed it, so one month changes a few hundred records of the 4,000 or so in the dataset. (Before #5163 the CIF and CSV deltas were almost the whole output at every resume, because the vaccine history was drawn again for everyone.)
