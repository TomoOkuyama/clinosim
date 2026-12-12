# `fhir_r4/provenance/` — US Core Provenance

## Purpose

Adds the FHIR `Provenance` resource to a US export so the USCDI v6
*Provenance* data class is present: the **author** of a record, the author's
**role**, the **time** it was authored and the author's **organization**. The
resources follow the US Core 9.0.0 `us-core-provenance` profile
(`Provenance.target`, `recorded`, `agent` with `type`, `who`, `onBehalfOf`,
`role`). It writes one file, `Provenance.ndjson`, and nothing else in the
export changes (CIF is untouched; JP output is byte-identical).

## Scope

- **In scope**: `build_provenance_resources` (`builder.py`) and the table
  `../reference_data/provenance-authorship.yaml` that says, per resource type,
  which field names the author and which field gives the authoring time.
- **Out of scope**: the clinical resources themselves (their builders set the
  `requester`, `recorder`, `performer` ... fields this pass reads), the
  Practitioner / PractitionerRole / Organization resources (built elsewhere;
  this pass only references them), and JP output (JP Core has no equivalent
  requirement; the pass runs only where the country profile uses `us_core`).

## Public API

```python
from clinosim.modules.output.fhir_r4.provenance import build_provenance_resources
# (entries, *, country, roster_map, snapshot_date, first_contact) -> list[dict]
```

`builder._build_bundle` calls it once per patient record, after the
after-death and after-snapshot gates, and appends the result to the bundle.
It is not a `_bb_*` registry builder because it reads the other builders'
finished output instead of the CIF record.

## Design decisions (five axes)

- **Data quality.** A Provenance names only what is in the export: every
  `target` is an emitted resource and every agent a roster Practitioner or the
  facility Organization (checked on a US cohort: 0 dangling references). The
  author is read from the resource itself (`requester`, `recorder`,
  `performer` ...), never invented: a resource with no Practitioner author (a
  vital sign with no measuring clinician, a historical immunization) gets no
  Provenance, because an empty author is ignorance while a made-up one is false.
  Types covered: AllergyIntolerance, CareTeam, Condition, DiagnosticReport,
  DocumentReference, Encounter, Immunization, MedicationRequest, Observation,
  Procedure, ServiceRequest (author = Practitioner) and Patient, Coverage,
  RelatedPerson (author = the facility, `Organization/hospital-main`, which
  registers them). Device, Goal, CarePlan, MedicationDispense and
  QuestionnaireResponse are not emitted yet; the child issues that add them
  add one row to the YAML.
- **Clinical coherence.** `agent[author].who` is the ordering clinician (orders,
  prescriptions), the recorder (problem list, allergy), the performer
  (procedure, result), the interpreting physician (diagnostic report), the
  attender (encounter) or the first participant (care team). `agent.role` is the
  author's PractitionerRole code (doctor, nurse ...), and `onBehalfOf` is the
  Organization of that PractitionerRole (department), which US Core constraint
  `provenance-1` requires for a Practitioner author. A second agent
  `transmitter` names the facility that produced the export (US Core: the entity
  that provided the copy).
- **Temporal coherence.** `recorded` is a timestamp the resource already carries
  and never a new draw: `authoredOn` of an order, `issued` of a result (else its
  effective time), `period.start` of an encounter, `recordedDate` of a
  condition ... A candidate later than the end of the snapshot day is skipped
  for the next one (a result issued after the snapshot falls back to its
  effective time), so `recorded` is never after the data ends. A date without a
  time of day is lifted to the start of the resource's Encounter when that
  Encounter starts on that day (a Provenance recorded at 00:00 of an encounter
  that starts at 10:00 would precede the encounter). The registered records
  (Patient, Coverage, RelatedPerson) are recorded at the patient's first contact.
- **Module responsibility.** The pass lives beside the other FHIR builders in its
  own subpackage, reads the finished bundle, and holds no clinical constants:
  the field paths are YAML data validated by a Pydantic model at load.
  Profile URL: `codes/data/fhir-profiles-us-core.yaml`; code system
  `provenance-participant-type`: `codes/data/hl7-provenance-participant-type.yaml`.
- **Statistical coherence.** No random draw, no shared RNG, no CIF change: the
  Provenance is a pure function of the finished bundle, so the same options give
  the same file, and no other resource moves.

## Batching and ids

A real EHR audit trail logs one transaction per save, so the records of one
type that one author wrote at one time in one encounter are the `target` list of
one Provenance (for types a bundle emits once per encounter: Observation,
DiagnosticReport, ServiceRequest, MedicationRequest, Procedure;
`batch_by_encounter: true` in the YAML). A record the export re-emits in every
encounter bundle of the patient and writes once (problem-list Condition,
allergy, immunization) and the encounter-level resources have one Provenance
each, keyed by the record, so the Provenance is written once with it. The id is
`prov-` + the first 12 hex digits of the SHA-256 of that key (encounter, type,
author, authoring time, or the record's own type and id): stable facts, never
list position, so adding or dropping another record does not rename it
([encounter lifecycle spec](../../../../../docs/design-guides/encounter-lifecycle-and-export-spec.md)).

## Determinism

No RNG, no seed offset. The output is sorted by id by the NDJSON writer like
every other file.

## Dependencies

`demographics.practitioner._build_practitioner_role` (role code and
organization of an author), `lib.common.system_coding`, `lib.ids.derive_opaque_id`,
`lib.fhir_time`, `lib.profile_meta`, `clinosim.timeutil.parse_iso_datetime`.

## Constants and configuration

`../reference_data/provenance-authorship.yaml` (per type: `author` paths,
`recorded` paths, `batch_by_encounter`; `organization_authored`;
`facility_organization`).

## Directory contents

```
provenance/
  __init__.py   re-exports build_provenance_resources
  builder.py    the pass: author, time, batching, ids, agents
  README.md / README.ja.md
```

## Testing

`tests/unit/output/test_us_core_provenance_4828.py` (shape, author, time, ceiling,
batching, stable ids, resolving references, JP has none). Conformance:
the HL7 validator (`-ig hl7.fhir.us.core#9.0.0 -locale en-US`) on a sample of a
US cohort reports 0 errors; the only warning is `dom-6` (no narrative), which
every resource of the export carries.
