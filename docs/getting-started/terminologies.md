# Terminologies: obtaining and updating

clinosim writes codes (a lab test, a diagnosis, a drug) and the names that go with them from published code lists, called **terminologies** here (the [glossary](../reference/glossary.md#codes-standards-and-data-formats) explains LOINC, JLAC10, ICD-10, FHIR, JP-CLINS and the other names on this page). Most of them ship inside clinosim. A few are published under terms that do not allow clinosim to hand them out, so you download them once with one command. This page says which is which, what to run for your country, and how to update.

You do not need to know the code lists to follow it. If you only want to generate US data, you can skip everything below: nothing has to be downloaded.

## Intended use and generated data

clinosim generates synthetic patient records for evaluating and testing health software, for education and for research. It is not designed to be built into products. clinosim is MIT licensed and puts no conditions of its own on the data it generates.

The generated data contains codes and names that belong to other organisations. Each output directory has a `THIRD_PARTY_NOTICES.txt` that lists them and the notices their owners ask for. Whoever uses or redistributes the data is responsible for those terms, and redistributing a generated dataset can carry more conditions than using it inside your own organisation.

Some names are not shipped with clinosim and are installed on your machine with `clinosim terminology fetch`. For Japan these are the ICD-10 names and the names of the 医科診療行為マスター (medical procedure master); run `clinosim terminology fetch --country jp` once. The rest of this page says which terminology is which.

## The short version

| You want | Run once |
|---|---|
| US data (`--country US`) | nothing |
| JP data (`--country JP`, `jp-100`, `jp-1000`) | `clinosim terminology fetch --country jp` |
| To check generated US files with the FHIR validator | `clinosim terminology fetch --country us --with-validation` |
| To check generated JP files with the FHIR validator | `clinosim terminology fetch --country jp --with-validation` |
| To see what is installed and which edition | `clinosim terminology status` (add `--country jp` to narrow it) |

Fetching needs network access and about as much disk space as a few documentation packages. It needs no Java and no other tool. It does not change any data you generated before.

## What ships inside clinosim and what you fetch

The list of every terminology clinosim uses is one file, `clinosim/codes/sources.yaml` (the "manifest"). For each terminology it records the edition clinosim was checked against, who publishes it, the licence facts read from the publisher's page, and how clinosim handles it:

| Handling | Meaning | What you do |
|---|---|---|
| `bundled-upstream` | the owner's published file is carried unmodified (under `clinosim/codes/upstream/`) and the names are read from it | nothing; it comes with `pip install clinosim` |
| `bundled-registry`, `bundled-snapshot` | clinosim carries only the extract it needs: the codes and names it can emit, not the whole list | nothing; it comes with `pip install clinosim` |
| `fetched-package` | a downloadable package that is **not** kept in the repository or the PyPI package | fetch it (below) |
| `fetched-file` | a single file the owner publishes (an Excel workbook, for example) that is **not** kept in the repository or the PyPI package; fetch downloads it from the owner's site and checks its SHA256 | fetch it (below) |
| `user-imported` | a content set you hold under your own licence. SNOMED CT is the one such source, and it is optional: US names come from the bundled SNOMED CT Global Patient Set | only if you hold a SNOMED CT licence: `clinosim terminology fetch snomed-ct --snomed-rf2 PATH --accept-license snomed-ct` (a release you downloaded) or `--tx-server URL` (a terminology server you are licensed to use) |
| `reference-only` | only an identifier or URL is used | nothing |

For Japan, `clinosim terminology fetch --country jp` fetches the packages below, two ICD-10 name lists and the procedure master. The packages are published by the Japan Association for Medical Informatics (日本医療情報学会, JAMI):

| Package | What clinosim reads from it | Fetched by |
|---|---|---|
| JP-CLINS (`clinical-information-sharing`) | the structure of the Japanese laboratory result record | `--country jp` |
| jpfhir-terminology | the 17-digit JLAC10 laboratory code lists | `--country jp` |
| JP Core, JP-eCheckup | only the FHIR validator uses them | `--country jp --with-validation` |

The two ICD-10 name lists are not shipped either, because they are the World Health Organization's classification (the Japanese one is its translation by the Ministry of Health, Labour and Welfare):

| File | What clinosim reads from it | Fetched by |
|---|---|---|
| the Ministry's ICD-10 basic classification table (`kihon2013.xlsx`, downloaded from mhlw.go.jp) | the Japanese name of every ICD-10 diagnosis code in Japanese output; required for JP | `--country jp` |
| WHO ICD-10 English titles (package `fhir.tx.support.r4`, about 6 MB) | the English title of an ICD-10 code in Japanese output; optional: without it an English request for such a code gets the code and no WHO text | `--country jp` (or `clinosim terminology fetch icd10-who`) |

The Ministry's page states that this ICD-10 based table is scheduled to be abolished on 2026-12-31 and that the ICD-11 based classification takes effect on 2027-01-01; the file stays at its address, and clinosim keeps following it until a later edition is chosen. US data uses ICD-10-CM, whose English names ship inside clinosim, and needs neither list.

The Japanese names of the procedure fee codes (K, D, G, J codes) are the 医科診療行為マスター of the 医療情報基盤・診療報酬審査支払機構, which clinosim does not ship either: `clinosim terminology fetch --country jp` downloads the current full file (`s_ALL<YYYYMMDD>.zip`, about 0.6 MB) from the link on the owner's [基本マスター page](https://www.hpdx.or.jp/seikyushiharai/tensuhyo/kihonmasta/kihonmasta_01.html) and stores it unchanged. The owner keeps only the newest file at that page and replaces it each month, so clinosim does not pin it by hash: it checks that the file has the expected structure and that every fee code clinosim uses has its row, and it uses the newest edition you hold. Once an edition is installed, `fetch` does not read the owner's page again; `clinosim terminology fetch --country jp --update` downloads a newer edition. Each Japanese output's `THIRD_PARTY_NOTICES.txt` states which edition (date and SHA-256) its names were read from. If the page cannot be read, `fetch` says so and names the manual route: download the file from that page yourself and run `clinosim terminology import ssk-medical-procedures PATH`. A Japanese run without the file stops with the same guidance and generates nothing; a US run needs it not.

For the US, the US Core implementation guide and the FHIR validator program (a Java file) are fetched with `--country us --with-validation`; US generation itself needs neither.

### Why JP packages are fetched, not shipped

The manifest records two statements about these packages, as read on 2026-12-12: the package file says `license: CC0-1.0`, while the copyright on the guide page and its resources reads "（一社）日本医療情報学会. CC BY-ND 4.0". Because the two differ, clinosim applies the stricter reading (the manifest field `handled_as` is `CC-BY-ND-4.0`): it does not redistribute the packages, it keeps the names it copies from them word for word, and it credits the publisher in `NOTICE`. This is a maintainer decision about how clinosim behaves, not legal advice and not a statement of what you may do; check the publisher's terms for your own use. The exact wording, the pages and the dates are in the manifest and in [`THIRD_PARTY_TERMINOLOGIES.md`](../../THIRD_PARTY_TERMINOLOGIES.md).

## Where the files go

`clinosim terminology fetch` downloads each package, checks its SHA256 checksum (a fingerprint of the file, recorded in the manifest) and the version written inside the package, and only then moves it into the **cache directory**. A failed download leaves nothing behind. A package that is already installed and verified is skipped; `--force` downloads it again.

The cache directory is, in this order:

1. the folder you pass with `--dir PATH` (on `fetch`, `status`, `validator`),
2. the folder named by the environment variable `CLINOSIM_TERMINOLOGY_DIR`,
3. otherwise a `terminology` folder inside a `clinosim` folder in your user cache folder: `~/Library/Caches` on macOS, `$XDG_CACHE_HOME` (or `~/.cache`) on Linux, `%LOCALAPPDATA%` on Windows.

When a run needs a package it looks in this order and takes the first match:

1. the directory named by the package's own environment variable, if you set it. For the JP packages this is `CLINOSIM_JP_CLINS_PKG_DIR` (a folder holding the package files; one folder may hold the files of both JP packages). `clinosim terminology status` prints the variable name for each package,
2. the cache directory above, under `<package id>#<version>/package/`,
3. `~/.fhir/packages/<package id>#<version>/package/`, the folder the standard FHIR tools (the `fhir` command, the HL7 validator) fill,
4. otherwise an error that names the package, the version and the command to run.

`clinosim terminology status` shows, for every package, the version pinned by the manifest, where it was found and which version is there.

## What you see if a package is missing

A JP run stops before generating anything:

```text
ERROR: JP-CLINS package not detected. `clinosim simulate --country JP`
requires either:
  - `clinosim terminology fetch --country jp` (downloads the JP-CLINS and
    jpfhir-terminology packages, checks their checksums, one time), OR
  - set $CLINOSIM_JP_CLINS_PKG_DIR to a directory holding the package files.
`clinosim terminology status --country jp` shows what is installed.
```

A JP run that finds the ministry's table missing stops the same way, naming the source `icd10-mhlw-ja`, the command `clinosim terminology fetch --country jp`, the address the file is downloaded from and the owner's licence page; nothing is generated and no other text is used instead. Run the command and start again.

Run the first command and start again. `--allow-legacy` exists only so that automated tests can run without the packages; it makes the JP laboratory codes the old 5-digit form that JP-CLINS does not accept, so do not use it to produce data.

## Updating

Editions are not updated by you one file at a time. The edition clinosim is checked against is written in the manifest, and the manifest ships with each clinosim release.

- **A new clinosim version names a newer edition.** After upgrading clinosim, run the same command again: `clinosim terminology fetch --country jp`. It sees that the pinned version is not in the cache and downloads it. The old copy stays in the cache (the folder name carries the version) until you delete it. Run `clinosim terminology status --country jp` first if you want to see the difference.
- **A publisher released a newer edition than clinosim names.** clinosim keeps using the pinned edition, so your data stays reproducible. Moving the pin is a change to the manifest (a pull request to clinosim, or your own edit if you work from a clone): change `version`, `url` and `sha256` of the package, then run `fetch`. The unit tests under `tests/unit/codes/` fail for any file that still names the old edition. The maintainer procedure is in the [terminology sources specification](../design-guides/terminology-sources-spec.md#5-update-workflow).
- **Content you obtained under your own licence** (the `user-imported` source SNOMED CT) is installed with `clinosim terminology fetch snomed-ct --snomed-rf2 PATH --accept-license snomed-ct`, which reads the preferred term of each concept clinosim uses from your release and writes only those to the cache, or with `--tx-server URL`. `clinosim terminology import SOURCE_ID PATH` only copies a file you hand it into the cache folder of a `user-imported` source and refuses any other source; no generation step reads a file brought in that way.

The same edition and the same options give the same data. If you compare datasets, record the clinosim version and the output of `clinosim terminology status --json`.

## Checking for newer editions

`clinosim terminology update --check` asks each source that publishes a machine-readable version listing whether a newer edition exists than the one clinosim uses. It changes nothing and downloads nothing.

```bash
clinosim terminology update --check            # all sources
clinosim terminology update --check --country jp
clinosim terminology update --check --json     # machine-readable
```

Each source gets one of three statuses:

- `up-to-date`: the newest published edition is the one clinosim uses.
- `newer available`: a newer edition is published. This is a prompt to decide whether to move to it, not an error.
- `unknown (reason)`: the owner publishes no machine-readable listing, or the request failed (no network, a changed page). This does not mean anything is wrong with your installation.

In CI, `--fail-on-newer` makes the command exit non-zero when any source has a newer edition.

## Refreshing the bundled extracts (maintainers)

Some sources are bundled as small verified extracts or as the owner's file (LOINC, RxNorm, ICD-10-CM, the MHLW drug-price list and others; see `clinosim terminology status`). They are rebuilt from the owner's service with one command, from a clone of the repository:

```bash
clinosim terminology refresh rxnorm --dry-run      # read the owner's service and report what would change
clinosim terminology refresh rxnorm                # rewrite the snapshots
clinosim terminology refresh yj-mhlw-price-list   # a source with no script prints its manual procedure
```

Change the edition in `clinosim/codes/sources.yaml` first, run the command, review the diff, then run `pytest tests/unit/codes -k terminology`. A source that has no public machine-readable service (CPT, the JP master Excel files and others) prints a manual procedure instead and exits with status 2; a fetched package (JP-CLINS, JP Core, ...) is refused because it is never bundled. Details: [terminology sources specification, section 4d](../design-guides/terminology-sources-spec.md#4d-refreshing-a-bundled-source).

## Offline and air-gapped machines

On a machine with network access run `clinosim terminology fetch --country jp`, then copy the whole cache directory (see "Where the files go") to the same relative place on the offline machine, or set `CLINOSIM_TERMINOLOGY_DIR` to the copied folder. Alternatively copy a folder of the package files and point `CLINOSIM_JP_CLINS_PKG_DIR` at it, or place the packages under `~/.fhir/packages/<package id>#<version>/package/`. Check with `clinosim terminology status --country jp`; it prints the location it found and the version there. The package id and version to look for are in the status output (for example `clinical-information-sharing#1.13.0`).

## Checking your output with the FHIR validator

`clinosim terminology fetch --country CC --with-validation` also downloads the validator program and the guides it needs. `clinosim terminology validator --country CC --jar` prints the path of the validator program, and `--home DIR` installs the guides where the validator looks (run it with `-Duser.home=DIR`). The repository scripts `scripts/validate_jp.sh` and `scripts/validate_us.sh` do this for you. The validator needs Java.

## What the released datasets were built with

The dataset presets (`us-100`, `us-1000`, `jp-100`, `jp-1000`) are built with the editions the manifest names for the version you installed. The editions at the time of writing are listed in the [datasheet](../reference/datasheet.md#terminology-editions); `clinosim terminology status` prints them for the version you installed. See [JP-CLINS](../jp-clins.md) for what the JP laboratory coding looks like.
