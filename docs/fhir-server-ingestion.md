# Loading clinosim output into a FHIR server

clinosim emits [HL7 FHIR R4 Bulk Data Access](https://hl7.org/fhir/uv/bulkdata/)
NDJSON — one file per `resourceType`. That format is designed to be
ingested by a FHIR server through a bulk `$import` operation (the guide itself defines only the export; HAPI FHIR documents [its `$import`](https://hapifhir.io/hapi-fhir/docs/server_jpa/bulk_data_import.html)). This page walks through loading `datasets/jp-100` into a
generic FHIR server (HAPI FHIR is used as the concrete example; other
FHIR-R4-conformant servers work the same way).

!!! note "Vendor neutrality"
    This guide does **not** depend on any commercial FHIR server. HAPI
    FHIR is used as a concrete OSS example because it's the most widely
    deployed HAPI-based JPA server. Any FHIR R4 Bulk Data-conformant
    server should accept the same input.

## Pre-requisites

- A clinosim output directory produced by `clinosim simulate --format fhir`
  or `clinosim dataset build <preset>`, e.g. `./jp-100/`.
- Docker (for the local HAPI FHIR example) or an existing FHIR R4 server
  with the Bulk Data `$import` operation enabled.
- `curl` or an HTTP client.

## Verify the output shape

```bash
$ ls jp-100/fhir_r4/
AllergyIntolerance.ndjson    DocumentReference.ndjson     Observation.ndjson
CareTeam.ndjson              Encounter.ndjson             Organization.ndjson
ClinicalImpression.ndjson    Endpoint.ndjson              Patient.ndjson
Composition.ndjson           FamilyMemberHistory.ndjson   Practitioner.ndjson
Condition.ndjson             ImagingStudy.ndjson          PractitionerRole.ndjson
Coverage.ndjson              Immunization.ndjson          Procedure.ndjson
Device.ndjson                Location.ndjson              RelatedPerson.ndjson
DeviceUseStatement.ndjson    MedicationAdministration.ndjson  ServiceRequest.ndjson
DiagnosticReport.ndjson      MedicationRequest.ndjson     Specimen.ndjson
manifest.json                _generator_metadata.json
```

The exact file set depends on which modules fire for the cohort —
`DeviceUseStatement.ndjson` (and the per-patient `Device` rows) emit
only when an inpatient transferred to the ICU received a CVC,
indwelling catheter or mechanical ventilator (`Device.ndjson` always
carries the shared facility infusion pump), and
`Specimen.ndjson` only when microbiology-cultures encounter chain
fires. A US cohort also has `Goal.ndjson` and `CarePlan.ndjson` (treatment
goals and the assessment and plan of chronic follow-up visits and
discharges) and `QuestionnaireResponse.ndjson` (the filled-in wellness-visit screening forms: social needs,
PHQ-9 depression, exercise); JP output has none of them.

Each `.ndjson` is one FHIR resource per line. `manifest.json` is the
Bulk Data descriptor pointing at those files.

## Recommended: `clinosim load`

`clinosim load` sends the cohort to any FHIR R4 server through the standard REST interface, with no server-specific code. It reads `fhir_r4/*.ndjson` line by line (a large cohort is never held in memory), builds transaction Bundles of `PUT [type]/[id]` entries (ids and references stay exactly as generated), and POSTs them to the server base in the load order of `clinosim/config/fhir_load.yaml` (the order of the curl loops below). Types that the cohort does not contain are skipped.

Look at what would be sent first. A dry run writes the Bundles as numbered JSON files and sends nothing:

```bash
clinosim load jp-100 --dry-run /tmp/jp-100-bundles
```

Then load:

```bash
clinosim load jp-100 --server http://localhost:8080/fhir
```

The command prints one line per resource type (sent, succeeded, failed, with the first error messages) and exits with 0 only when every entry was accepted.

| Option | Default | Description |
|---|---|---|
| `--server URL` | required unless `--dry-run` | FHIR base URL |
| `--batch-size N` | 200 | Resources per Bundle |
| `--method transaction\|batch\|import` | `transaction` | `transaction` is accepted or rejected as a whole; `batch` lets each entry succeed or fail on its own; `import` uses the Bulk Data `$import` operation (see **Larger cohort** below) |
| `--source-base-url URL` | required with `--method import` | URL under which the server fetches `<type>.ndjson` |
| `--import-timeout SEC` | 3600 | Seconds to wait for the import job to finish |
| `--header "Name: value"` | none | Extra HTTP header; repeatable |
| `--bearer-token-env VAR` | none | Read a bearer token from the environment variable `VAR` (keeps it out of shell history) |
| `--types A,B` | all present | Load only these resource types |
| `--dry-run DIR` | off | Write the Bundles to `DIR` and send nothing |
| `--timeout`, `--max-retries` | 120 s, 5 | Request timeout and retries per Bundle |
| `--continue-on-error` | off | Keep going after a failed Bundle (the exit code is still non-zero) |
| `--delete-after-load` | off | After everything loaded, delete the loaded files (see below) |

Requests that fail with 429, 502, 503 or 504, or with a dropped connection, are retried with exponential backoff; a `Retry-After` header from the server is honoured. Header values and tokens are never printed, not even in error messages.

```bash
export FHIR_TOKEN=...   # the token itself never appears on the command line
clinosim load jp-100 --server https://fhir.example.org/fhir --bearer-token-env FHIR_TOKEN
```

If the server rejects a reference to a resource that has not been loaded yet, the command says so and names the setting to change (see [Server configuration notes](#server-configuration-notes)); it does not rewrite references.

### Deleted resources (a resumed run)

A resumed run (`simulate --resume`) writes only what changed, and lists the resources that no longer exist in `fhir_r4/_deleted.ndjson`, one `{"resourceType": ..., "id": ...}` per line (no file when nothing was deleted). After every upsert succeeded, `clinosim load` sends them as `DELETE [type]/[id]` entries in transaction Bundles (batch Bundles with `--method batch`), in the reverse of the load order, so that a referencing resource goes before the resource it refers to. With `--method import` the client sends them after the import job completed. If any upsert failed, no delete is sent.

A resource the server does not have (any more) counts as deleted, so a delta can be loaded again. What a Bundle could not delete is tried once more in one Bundle, then one resource at a time, and every refusal is printed with its resource. A failed delete is a load failure (exit code 1). The summary has a line `<type> (delete)` per type. `--types` limits the deletes to the named types.

A server may refuse to delete a resource that another resource still refers to (HAPI FHIR: setting `hapi.fhir.enforce_referential_integrity_on_delete`, HTTP 409). The delta normally deletes or updates the referring resources too.

### Deltas of a dataset home

For the outputs of a dataset home (`simulate --save-state` / `--resume`), the home records per server which delta is loaded (`HOME/loaded.json`). `clinosim load` first loads, oldest first, every earlier delta the server does not have yet, and refuses a delta older than the loaded one. See [Incremental generation](reference/incremental-generation.md#loading-the-deltas-into-a-fhir-server).

### Deleting the output after the load

```bash
clinosim load HOME/deltas/2026-01-02 --server http://localhost:8080/fhir --delete-after-load
```

With `--delete-after-load`, and only when every upsert and delete succeeded, the loaded output is removed: the files of `fhir_r4/` that the run wrote, and the files of the `cif/` and `csv/` directories next to it. The argument is the output directory or its `fhir_r4/`. The CIF of the run is deleted with it, so keep a copy first if you want to narrate or export it again; the saved state (`HOME/state/`) is never touched.

- Only files of the run's layout are removed: those `fhir_r4/manifest.json` lists (with `manifest.json`, `_deleted.ndjson` and `_generator_metadata.json`), the CIF files, and the CSV tables. Any other file stays and is named in the output. `cif/` and `csv/` are left alone when `cif/metadata.json` is not that of a clinosim CIF. `catalog/`, `summary/`, logs and notices beside them stay.
- A success answer counts only when the server acknowledges every entry of the Bundle.
- The command refuses (exit code 2, nothing sent) with `--types` or `--dry-run`; when the directory is not a clinosim output or a file listed in the manifest is missing; when it is inside a `state/` directory or holds one; and when it holds a symbolic link. The path you name is resolved first, so it may itself be a link to the output directory; links inside the output are never followed.
- If a file changed while it was being loaded, nothing is deleted.

## Option A — Local HAPI FHIR (Docker)

The curl loops in step 2 below do by hand what `clinosim load` does; they remain as a fallback when you cannot run clinosim next to the server.

### 1. Start the server

```bash
docker run -d --name hapi-fhir \
    -p 8080:8080 \
    -e hapi.fhir.default_encoding=json \
    -e hapi.fhir.bulk_export_enabled=true \
    -e hapi.fhir.bulk_import_enabled=true \
    -e hapi.fhir.fhir_version=R4 \
    -e hapi.fhir.enforce_referential_integrity_on_write=false \
    hapiproject/hapi:latest
```

`enforce_referential_integrity_on_write=false` lets the server accept a
reference to a resource that has not been loaded yet. clinosim output
needs this because some references point forward no matter which order
you load in (see [Why load order alone is not enough](#why-load-order-alone-is-not-enough)).

Wait until the health probe reports the server is up:

```bash
until curl -sf http://localhost:8080/fhir/metadata > /dev/null; do sleep 2; done
echo "HAPI FHIR ready at http://localhost:8080/fhir"
```

### 2. Push the NDJSON files

clinosim's resources reference each other by their own ids
(`Encounter/enc-…`, `Patient/pt-…`). Load every resource with
`PUT [base]/[type]/[id]` so the server stores it under that same id.
Do **not** `POST` to `[base]/[type]`: a create assigns a new
server-side id, and every reference to the original id stops
resolving.

A `PUT` to an id that does not exist yet creates the resource
("update as create"). The server must allow client-assigned ids;
HAPI FHIR does by default for ids that are not purely numeric, which
covers all clinosim ids. The `id` inside each NDJSON line already
matches the URL, as FHIR requires for `PUT`.

**Small cohort — one `PUT` per resource (works on any FHIR R4 server
that supports update-as-create):**

```bash
BASE=http://localhost:8080/fhir
SRC=jp-100/fhir_r4

# Every resource type clinosim can emit, in an order where most
# references point at resources already loaded. Types that a cohort did
# not produce are skipped.
for rt in Organization Endpoint Practitioner Location PractitionerRole \
          Patient RelatedPerson Coverage Device Encounter Condition AllergyIntolerance \
          FamilyMemberHistory Immunization ServiceRequest Specimen QuestionnaireResponse Observation \
          ImagingStudy DiagnosticReport MedicationRequest MedicationAdministration MedicationDispense MedicationStatement \
          Procedure DeviceUseStatement ClinicalImpression CareTeam Goal CarePlan \
          DocumentReference Composition Provenance
do
    [ -f "${SRC}/${rt}.ndjson" ] || continue
    echo "== Loading ${rt} =="
    while IFS= read -r line; do
        [ -z "$line" ] && continue
        id=$(printf '%s' "$line" | jq -r '.id')
        printf '%s' "$line" | curl -sSf -X PUT \
            -H 'Content-Type: application/fhir+json' \
            --data-binary @- \
            "${BASE}/${rt}/${id}" > /dev/null
    done < "${SRC}/${rt}.ndjson"
done
```

The list above covers all 33 resource types the FHIR writer can emit (`Provenance`, `Goal`, `CarePlan`, `MedicationDispense` and `QuestionnaireResponse` only in a US cohort).
To check that a cohort contains nothing the loop would skip, compare it
with `manifest.json`:

```bash
jq -r '.output[].type' "${SRC}/manifest.json" | sort
```

**Medium cohort — transaction Bundles of `PUT` entries:** one HTTP
round trip per chunk instead of per resource. Each entry carries
`request.method = PUT` and `request.url = [type]/[id]`, so ids are kept
exactly as with the loop above.

```bash
for rt in Organization Endpoint Practitioner Location PractitionerRole \
          Patient RelatedPerson Coverage Device Encounter Condition AllergyIntolerance \
          FamilyMemberHistory Immunization ServiceRequest Specimen QuestionnaireResponse Observation \
          ImagingStudy DiagnosticReport MedicationRequest MedicationAdministration MedicationDispense MedicationStatement \
          Procedure DeviceUseStatement ClinicalImpression CareTeam Goal CarePlan \
          DocumentReference Composition Provenance
do
    [ -f "${SRC}/${rt}.ndjson" ] || continue
    echo "== Loading ${rt} =="
    # 500 resources per transaction
    jq -c -n --arg rt "$rt" '
        def chunks(n): [inputs] | range(0; length; n) as $i | .[$i:$i+n];
        chunks(500)
        | {resourceType: "Bundle", type: "transaction",
           entry: [ .[] | {resource: .,
                           request: {method: "PUT", url: "\($rt)/\(.id)"}} ]}
    ' "${SRC}/${rt}.ndjson" |
    while IFS= read -r bundle; do
        printf '%s' "$bundle" | curl -sSf -X POST \
            -H 'Content-Type: application/fhir+json' \
            --data-binary @- \
            "${BASE}" > /dev/null
    done
done
```

A transaction is posted to the server base (`POST [base]`); that is the
standard way to submit a Bundle and does not create new ids for the
`PUT` entries inside it.

#### Why load order alone is not enough

The order above loads most reference targets first, but clinosim output
always contains references that point forward:

- `Encounter.diagnosis.condition` and `Encounter.reasonReference`
  point at `Condition`, while `Condition.encounter` points back at
  `Encounter` — no order satisfies both.
- Within a single file, `Location.partOf`, `Organization.partOf` and
  `DocumentReference.relatesTo.target` can point at a row that appears
  later in the same file.

So the server must accept references to resources that are not there
yet. On HAPI FHIR that is
`hapi.fhir.enforce_referential_integrity_on_write=false` (set in the
`docker run` above); on other servers, turn off the equivalent
on-write reference check for the duration of the load. Once every file
is loaded, all references resolve.

**Larger cohort — `$import`:**

With the Bulk Data `$import` operation the server fetches the NDJSON files itself and keeps the `id` in each line, so references resolve the same way as with `PUT`. `clinosim load --method import` sends one kick-off that names a URL per resource type (`--source-base-url` plus `/<type>.ndjson`), polls the status URL the server returns, and prints the outcome per type. Nothing else is sent: no resource content leaves through this command.

1\. Make the files reachable by the server. Serve the `fhir_r4/` folder over HTTP, or upload it to object storage, keeping the file names. HAPI FHIR refuses a file whose `Content-Type` is not NDJSON, JSON or plain text, and a plain `python3 -m http.server` sends `.ndjson` as `application/octet-stream`, so set the type (run this in a second terminal; it listens on all interfaces, so stop it after the load):

```bash
cd jp-100/fhir_r4
python3 -I -c "import http.server as h; h.SimpleHTTPRequestHandler.extensions_map['.ndjson'] = 'application/fhir+ndjson'; h.test(h.SimpleHTTPRequestHandler, port=9000)"
```

2\. Start the server with bulk import enabled (`hapi.fhir.bulk_import_enabled=true`, as in the `docker run` above) and run:

```bash
clinosim load jp-100 --server http://localhost:8080/fhir \
    --method import --source-base-url http://host.docker.internal:9000
```

`host.docker.internal` is how a server in a container reaches the machine that runs it. On Linux add `--add-host=host.docker.internal:host-gateway` to the `docker run` command.

The command exits with 0 only when the job completed and the server reported every resource of every file as stored. It waits as long as `Retry-After` asks (HAPI FHIR asks for 120 seconds, so even a small cohort takes a few minutes) and stops waiting after `--import-timeout` seconds (default 3600); the job then goes on in the server, and the message names its status URL. `--header`, `--bearer-token-env`, `--types`, `--timeout`, `--max-retries` and `--dry-run` (which writes the kick-off `Parameters` instead of sending them) work as above; `--batch-size` and `--continue-on-error` have no effect. The status URL must have the same scheme, host and port as `--server`, so that your headers are never sent elsewhere.

The URL given to `--source-base-url` takes no user name, password or query string, so a store that needs a signature in each file URL cannot be used this way.

The kick-off parameters (`inputFormat`, and one `input` with `type` and `url` per file) and the status report are those of HAPI FHIR, checked against its 8.12.0 sources. Other servers may need different parameters or report the result differently; in that case the command reports a failure rather than guessing.

### 3. Verify

```bash
BASE=http://localhost:8080/fhir

# Count Patients — should match your preset population.
curl -s "${BASE}/Patient?_summary=count" | jq '.total'

# Pull a physiologically-derived PT-INR observation (a JP cohort codes it with the
# JLAC10 code of JP-CLINS; a US cohort with LOINC 6301-6).
curl -s "${BASE}/Observation?category=laboratory&code=http://jpfhir.jp/fhir/clins/CodeSystem/JLAC10/JP_CLINS_ObsLabResult_CoreLabo_CS%7C2B030000002299857&_count=1" \
    | jq '.entry[0].resource | {id, valueQuantity, interpretation}'

# Confirm JP Core profile declarations survived the round trip.
curl -s "${BASE}/Patient?_count=1" \
    | jq '.entry[0].resource.meta.profile'
```

## Option B — Other FHIR R4 servers

Any server that offers a bulk [`$import`](https://hapifhir.io/hapi-fhir/docs/server_jpa/bulk_data_import.html)
operation for Bulk Data NDJSON accepts the same NDJSON payload. Examples include:

- **HAPI FHIR** (the OSS reference, walked through above).
- **Microsoft FHIR Server** (Azure API for FHIR).
- **Google Cloud Healthcare API FHIR store**.
- **InterSystems IRIS for Health FHIR Server** — supports `$import`;
  see the vendor documentation. This is listed here as an example of a
  conformant server, not as a required dependency.

If your server does not implement `$import`, the `PUT` approaches from
Option A (one request per resource, or transaction Bundles of `PUT`
entries) work on any server that supports update-as-create, at the cost
of higher wire overhead.

## Server configuration notes

`clinosim load` uses only the standard FHIR REST interface, so the server decides a few things. Check these before a large load.

- **References to resources not loaded yet.** Some clinosim references point forward whatever the order (see [Why load order alone is not enough](#why-load-order-alone-is-not-enough)). A server that checks references on write rejects them. On **HAPI FHIR** set `hapi.fhir.enforce_referential_integrity_on_write=false` (an environment variable of the Docker image, as in Option A). A CI job loads a small US and a small JP cohort with `clinosim load` into a pinned HAPI FHIR image started with this setting and checks that the resource counts equal the NDJSON line counts; it runs nightly, and on pull requests that change the loading code.
- **Client-assigned ids.** The loader sends `PUT [type]/[id]`, so the server must accept update-as-create. HAPI FHIR does for ids that are not purely numeric, which covers every clinosim id.
- **One dataset per server, database or partition.** Ids are unique within one dataset, not across datasets, and the loader's `PUT [type]/[id]` overwrites a resource whose id already exists. The directory resources (Practitioner, PractitionerRole, Location, Organization) describe the same synthetic hospital in every dataset and share their ids by design. Patient-level resources can share ids too: two 40-person US datasets with seeds 42 and 43 shared 840 ids (Provenance, Observation, FamilyMemberHistory and RelatedPerson among them), and a US and a JP dataset with seed 42 shared 585, including Patient. Loading a second dataset into the same place therefore replaces and mixes records of the first without any error. Give each dataset its own server, database or partition.
- **Other products** (for example InterSystems IRIS for Health). The id policy, the reference check on write, profile validation and the maximum Bundle size are product settings. See the vendor documentation; this guide states no behaviour of such products that it has not verified. If a server limits the Bundle size, lower `--batch-size`.

## Troubleshooting

### Reference integrity errors

Symptom: `Invalid reference: Patient/… — no such resource`, or (HAPI
FHIR) `HAPI-1094: Resource Condition/… not found, specified in path:
Encounter.reasonReference` while loading `Encounter`.

Cause: the server checks references on write, and the resource being
loaded points at one that has not been loaded yet. Some of these
forward references are unavoidable (see
[Why load order alone is not enough](#why-load-order-alone-is-not-enough)).

Fix: disable the on-write reference check for the load
(`hapi.fhir.enforce_referential_integrity_on_write=false` on HAPI
FHIR), load in the order shown in the loop above, then re-enable the
check if you want it for later writes.

### References that point at missing ids

Symptom: the load succeeds, but searches such as
`Encounter?subject=Patient/pt-…` return nothing, or references show up
as unresolved.

Cause: the resources were created with `POST [base]/[type]`, so the
server assigned new ids and the clinosim ids in references no longer
match anything.

Fix: delete the loaded data and load again with
`PUT [base]/[type]/[id]` (or transaction Bundles of `PUT` entries) as
shown above.

### JP Core profile validation failures

Symptom: `MalformedResourceException: does not conform to profile
http://jpfhir.jp/fhir/core/StructureDefinition/JP_Patient`.

Cause: the target server does not have JP Core StructureDefinition
resources loaded, so validation fails on any resource that declares a
JP Core profile in `meta.profile`.

Fix: either

- disable strict profile validation on the ingesting server (fastest
  for smoke testing);
- or preload the JP Core profile pack from
  <https://jpfhir.jp/fhir/core/> into the server's terminology store.

### Import job fails or does not finish

Symptom: `clinosim load --method import` ends with an error from the job, or says that the job did not finish in time.

Causes and fixes:

- `Received HTTP … from URL` or a connection error: the server cannot fetch the files. Check `--source-base-url` from where the server runs; in a Linux container `host.docker.internal` needs `--add-host=host.docker.internal:host-gateway`.
- `Received content type … from URL`: the file server sends an unsupported `Content-Type`; serve `.ndjson` as `application/fhir+ndjson` as shown under **Larger cohort**.
- The kick-off is rejected: bulk import is not enabled (`hapi.fhir.bulk_import_enabled=true`), or the server expects other parameters.
- Not finished in time: raise `--import-timeout`, and look at the server log before starting a second job.

### Determinism check after ingestion

If you want to verify that the ingested cohort matches the source
tarball byte-for-byte (round-trip), export it back out and diff:

```bash
curl -sSf "${BASE}/Patient?_count=99999&_format=ndjson" > exported/Patient.ndjson
# (repeat per resourceType, then compare sha256sum with the original)
```

The order of rows in the exported NDJSON is server-dependent, so sort
before diffing:

```bash
sort exported/Patient.ndjson > exported/Patient.sorted.ndjson
sort jp-100/fhir_r4/Patient.ndjson > original/Patient.sorted.ndjson
diff original/Patient.sorted.ndjson exported/Patient.sorted.ndjson
```

## See also

- [FHIR R4 Bulk Data Access spec](https://hl7.org/fhir/uv/bulkdata/)
- [HAPI FHIR docs](https://hapifhir.io/hapi-fhir/docs/)
- [jpfhir.jp — JP Core FHIR profile](https://jpfhir.jp/fhir/core/)
- clinosim [Reproducibility](development/reproducibility.md) — verify
  the source cohort byte-identity before you ingest anything.
- clinosim [Evaluation](eval.md) — score the source cohort with
  `clinosim eval` before ingesting so any determinism / clinical /
  locale finding is investigated up front, not blamed on the server.
