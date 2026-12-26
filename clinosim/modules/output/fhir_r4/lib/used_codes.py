"""Catalog of the codes a dataset uses, accumulated while the FHIR export writes.

A consumer that loads a dataset into an EHR or a data platform needs to know,
before loading, every code that appears in the data. The catalog is built by
feeding each resource to :meth:`UsedCodesCatalog.observe` at the moment the
FHIR writer emits it, so it always matches the written data and costs no
second pass over the NDJSON. It is written once, at the end of the export, to
``catalog/codes-used.ndjson`` next to ``fhir_r4/``; nothing is added inside
``fhir_r4/``.

One line per ``(kind, system, code)`` (medications also per route text), in FHIR
terms only. The fields, the kinds and the resource locations they come from are
specified in ``clinosim/modules/output/fhir_r4/README.md`` ("Used-codes
catalog"). The accumulator keeps one entry per distinct key and, per entry, a
set of interned patient ids, so its size follows the number of distinct codes,
not the number of resources.

Two kinds are catch-alls, so a coded element a release adds appears without a
change here: ``coded-element`` (every Coding at an element no specific kind
covers, extensions included, except the status-like elements of
:data:`FIXED_VALUE_SET_ELEMENTS`) and ``unit`` (every Quantity with a code).

The accumulator reads only what the emitted resource states. A kind-specific
attribute the resource does not carry (for example an RxNorm term type) is not
derived from reference data and is absent.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterator
from typing import Any

from clinosim.codes.snomed_concepts import NO_GROWTH

CATALOG_DIRNAME = "catalog"
CATALOG_FILENAME = "codes-used.ndjson"
METADATA_KEY = "used_codes_catalog"

# Observation.identifier system of the organism-isolate Observation written by
# the microbiology builder (``mb-organism-observation-key``). Kept as a suffix
# match so the catalog does not import the builder.
_ORGANISM_KEY_SUFFIX = "mb-organism-observation-key"

# Observation.category code -> catalog kind. A survey Observation with an
# integer value is an assessment score (GCS, NEWS, Barthel, Braden, Morse).
_CATEGORY_KIND = {"laboratory": "lab", "vital-signs": "vital-sign"}

# Elements bound to a fixed FHIR value set (the status-like ones). Their codes
# are defined by the FHIR specification, not by the data or the country, so the
# catch-all ``coded-element`` kind leaves them out. The match is on the last
# segment of the element path, so ``Condition.clinicalStatus`` and
# ``Encounter.priority`` are both left out. The one list of these names.
FIXED_VALUE_SET_ELEMENTS = frozenset(
    {"status", "clinicalStatus", "verificationStatus", "intent", "priority", "use", "gender"}
)

# Kind of the catch-all (a Coding at an element no specific kind covers) and of
# the Quantity unit lines (every Quantity that carries a code).
CODED_ELEMENT_KIND = "coded-element"
UNIT_KIND = "unit"

Key = tuple[str, str, str, str, str, str | None]
Attr = tuple[Any, ...]


class _Entry:
    """Accumulated state of one catalog line."""

    __slots__ = ("attrs", "count", "display", "key", "patients", "text")

    def __init__(self, key: Key, display: str | None, text: str | None) -> None:
        self.key = key
        self.display = display
        self.text = text
        self.count = 0
        self.patients: set[int] = set()
        self.attrs: dict[str, set[Attr]] = {}

    def add(self, name: str, value: Attr) -> None:
        self.attrs.setdefault(name, set()).add(value)


def _codings(concept: Any) -> list[dict]:
    """The codings of a CodeableConcept that carry a code (text-only concepts have none)."""
    if not isinstance(concept, dict):
        return []
    return [c for c in concept.get("coding") or [] if isinstance(c, dict) and c.get("code")]


def _ref_id(ref: Any) -> str:
    return str(ref.get("reference", "")) if isinstance(ref, dict) else ""


def _tidy(mapping: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in mapping.items() if v not in (None, "", [])}


def _quantity_unit(q: Any) -> str | None:
    if isinstance(q, dict):
        return q.get("code") or q.get("unit")
    return None


class UsedCodesCatalog:
    """Accumulates the codes of the emitted resources and writes the catalog."""

    def __init__(self, *, release: bool = False) -> None:
        # A release catalog (every code a version can emit) has the same lines
        # without the usage fields ``count`` and ``patients``.
        self._release = release
        self._entries: dict[Key, _Entry] = {}
        self._patient_ids: dict[str, int] = {}
        # Specimen type by id, and Observations seen before their Specimen, for
        # the bundle being written (cleared by end_bundle, so they stay small).
        self._specimens: dict[str, tuple[str, str, str | None]] = {}
        self._pending: list[tuple[list[_Entry], str]] = []
        # Element paths the specific kinds counted for the resource being
        # observed; the catch-all skips them.
        self._covered: set[str] = set()
        self._handlers: dict[str, Callable[[dict], None]] = {
            "MedicationRequest": self._medication_request,
            "Observation": self._observation,
            "ImagingStudy": self._imaging_study,
            "Condition": self._condition,
            "Procedure": self._procedure,
            "DocumentReference": self._document_reference,
            "Immunization": self._immunization,
            "AllergyIntolerance": self._allergy_intolerance,
            "Specimen": self._specimen,
            "ServiceRequest": self._service_request,
            "DiagnosticReport": self._diagnostic_report,
            "Encounter": self._encounter,
            "RelatedPerson": self._related_person,
            "FamilyMemberHistory": self._family_member_history,
            "Flag": self._flag,
            "Coverage": self._coverage,
            "Composition": self._composition,
            "MedicationAdministration": self._medication_administration,
            "MedicationDispense": self._medication_dispense,
        }

    # ---- feeding -------------------------------------------------------

    def observe(self, resource: dict) -> None:
        """Account for one resource exactly as the writer emits it."""
        self._covered = set()
        handler = self._handlers.get(resource.get("resourceType", ""))
        if handler is not None:
            handler(resource)
        self._catch_all(resource)

    def end_bundle(self) -> None:
        """Resolve per-bundle references (Observation -> Specimen) and clear them."""
        for entries, spec_id in self._pending:
            spec = self._specimens.get(spec_id)
            if spec is not None:
                for entry in entries:
                    entry.add("specimens", spec)
        self._pending.clear()
        self._specimens.clear()

    # ---- accumulation --------------------------------------------------

    def _patient(self, resource: dict) -> int | None:
        ref = (
            _ref_id(resource.get("subject")) or _ref_id(resource.get("patient")) or _ref_id(resource.get("beneficiary"))
        )
        if not ref and resource.get("resourceType") == "Patient" and resource.get("id"):
            ref = f"Patient/{resource['id']}"
        if not ref:
            return None
        return self._patient_ids.setdefault(ref, len(self._patient_ids))

    def _count(
        self,
        kind: str,
        resource: dict,
        element: str,
        concept: Any,
        *,
        route: str | None = None,
    ) -> list[_Entry]:
        """Count every coded coding of ``concept`` once for this resource."""
        rtype = resource["resourceType"]
        self._covered.add(f"{rtype}.{element}")
        pid = self._patient(resource)
        text = concept.get("text") if isinstance(concept, dict) else None
        seen: dict[Key, _Entry] = {}
        for coding in _codings(concept):
            key: Key = (kind, rtype, element, str(coding.get("system") or ""), str(coding["code"]), route)
            if key in seen:
                continue
            entry = self._entries.get(key)
            if entry is None:
                entry = self._entries[key] = _Entry(key, coding.get("display") or None, text or None)
            entry.count += 1
            if pid is not None:
                entry.patients.add(pid)
            seen[key] = entry
        return list(seen.values())

    def _medication(self, res: dict, element: str, route: dict[str, Any], dose: Any) -> list[_Entry]:
        """A ``medication`` line per coding of ``element`` and route text.

        ``route`` is the route CodeableConcept and ``dose`` the dose Quantity the
        resource states; the route coding, the dose unit and the other codings of
        the same concept (a product and its ingredient) become attributes.
        """
        concept = res.get(element)
        entries = self._count("medication", res, element, concept, route=route.get("text") or None)
        route_coding = (_codings(route) or [{}])[0]
        dose_unit = _quantity_unit(dose)
        codings = _codings(concept)
        for entry in entries:
            if route_coding:
                entry.add(
                    "route_coding",
                    (route_coding.get("system"), route_coding.get("code"), route_coding.get("display")),
                )
            if dose_unit:
                entry.add("dose_units", (dose_unit,))
            # The other codings of the same concept: a product and its ingredient
            # are carried together, in the order the resource states them.
            for other in codings:
                if (other.get("system"), other["code"]) != (entry.key[3], entry.key[4]):
                    entry.add("co_coded", (other.get("system"), other["code"], other.get("display")))
        return entries

    @staticmethod
    def _first_dosage(res: dict) -> tuple[dict[str, Any], dict[str, Any], Any]:
        """The route CodeableConcept and dose Quantity of ``dosageInstruction[0]``."""
        dosage = (res.get("dosageInstruction") or [None])[0]
        dosage = dosage if isinstance(dosage, dict) else {}
        route: dict[str, Any] = dosage["route"] if isinstance(dosage.get("route"), dict) else {}
        dose = (dosage.get("doseAndRate") or [{}])[0]
        return dosage, route, dose.get("doseQuantity") if isinstance(dose, dict) else None

    def _medication_request(self, res: dict) -> None:
        _dosage, route, dose = self._first_dosage(res)
        self._medication(res, "medicationCodeableConcept", route, dose)

    def _medication_dispense(self, res: dict) -> None:
        _dosage, route, dose = self._first_dosage(res)
        self._medication(res, "medicationCodeableConcept", route, dose)

    def _observation_kind(self, res: dict) -> str:
        cats = {
            c.get("code")
            for cat in res.get("category") or []
            if isinstance(cat, dict)
            for c in cat.get("coding") or []
            if isinstance(c, dict)
        }
        for cat_code, kind in _CATEGORY_KIND.items():
            if cat_code in cats:
                return kind
        if "survey" in cats and "valueInteger" in res:
            return "nursing-score"
        return "observation"

    def _observation(self, res: dict) -> None:
        kind = self._observation_kind(res)
        entries = self._count(kind, res, "code", res.get("code"))
        value_types = tuple(sorted(k[5:] for k in res if k.startswith("value") and k != "value"))
        unit = _quantity_unit(res.get("valueQuantity"))
        ranges = [self._range(r) for r in res.get("referenceRange") or [] if isinstance(r, dict)]
        components = [
            (c.get("system"), c["code"], c.get("display"), _quantity_unit(comp.get("valueQuantity")))
            for comp in res.get("component") or []
            if isinstance(comp, dict)
            for c in _codings(comp.get("code"))
        ]
        spec_id = _ref_id(res.get("specimen")).removeprefix("Specimen/")
        for entry in entries:
            for vt in value_types:
                entry.add("value_types", (vt,))
            if unit:
                entry.add("units", (unit,))
            for rng in ranges:
                entry.add("reference_ranges", rng)
            for comp in components:
                entry.add("components", comp)
        if spec_id and entries:
            self._pending.append((entries, spec_id))
        # The coded value of any Observation, with the Observation code it answers.
        value = res.get("valueCodeableConcept")
        if value is not None and entries:
            answers = [(e.key[3], e.key[4], e.display) for e in entries]
            for answer in self._count("observation-value", res, "valueCodeableConcept", value):
                for a in answers:
                    answer.add("answers", a)
        # The isolate of a culture: the coded value of the organism Observation.
        if any(
            str(i.get("system", "")).endswith(_ORGANISM_KEY_SUFFIX)
            for i in res.get("identifier") or []
            if isinstance(i, dict)
        ):
            concept = res.get("valueCodeableConcept")
            if not any(c["code"] == NO_GROWTH for c in _codings(concept)):
                self._count("organism", res, "valueCodeableConcept", concept)

    @staticmethod
    def _range(rng: dict) -> Attr:
        low, high = rng.get("low"), rng.get("high")
        types = _codings(rng.get("type"))
        applies = tuple(sorted(str(c["code"]) for a in rng.get("appliesTo") or [] for c in _codings(a)))
        return (
            low.get("value") if isinstance(low, dict) else None,
            high.get("value") if isinstance(high, dict) else None,
            _quantity_unit(low) or _quantity_unit(high),
            rng.get("text"),
            types[0]["code"] if types else None,
            applies,
        )

    def _specimen(self, res: dict) -> None:
        codings = _codings(res.get("type"))
        if codings and res.get("id"):
            coding = codings[0]
            self._specimens[str(res["id"])] = (
                str(coding.get("system") or ""),
                str(coding["code"]),
                coding.get("display") or None,
            )

    def _imaging_study(self, res: dict) -> None:
        series = [s for s in res.get("series") or [] if isinstance(s, dict)]
        modalities: dict[tuple, Attr] = {}
        for m in [*(res.get("modality") or []), *(s.get("modality") for s in series)]:
            if isinstance(m, dict) and m.get("code"):
                modalities.setdefault((m.get("system"), m["code"]), (m.get("system"), m["code"], m.get("display")))
        body_sites = {
            (b.get("system"), b["code"], b.get("display"))
            for b in (s.get("bodySite") for s in series)
            if isinstance(b, dict) and b.get("code")
        }
        for concept in res.get("procedureCode") or []:
            for entry in self._count("imaging", res, "procedureCode", concept):
                for m in modalities.values():
                    entry.add("modalities", m)
                for b in body_sites:
                    entry.add("body_sites", b)

    def _condition(self, res: dict) -> None:
        self._count("diagnosis", res, "code", res.get("code"))

    def _procedure(self, res: dict) -> None:
        self._count("procedure", res, "code", res.get("code"))
        self._count_each("body-site", res, "bodySite", res.get("bodySite"))
        self._count_each("diagnosis", res, "reasonCode", res.get("reasonCode"))

    def _document_reference(self, res: dict) -> None:
        self._count("document-type", res, "type", res.get("type"))

    def _immunization(self, res: dict) -> None:
        self._count("vaccine", res, "vaccineCode", res.get("vaccineCode"))
        self._count("body-site", res, "site", res.get("site"))
        self._count("route", res, "route", res.get("route"))

    def _allergy_intolerance(self, res: dict) -> None:
        self._count("allergen", res, "code", res.get("code"))
        for reaction in res.get("reaction") or []:
            if isinstance(reaction, dict):
                self._count_each("reaction", res, "reaction.manifestation", reaction.get("manifestation"))

    def _count_each(self, kind: str, resource: dict, element: str, concepts: Any) -> list[_Entry]:
        """:meth:`_count` for an element that is a list of CodeableConcepts."""
        entries: list[_Entry] = []
        for concept in concepts if isinstance(concepts, list) else []:
            entries += self._count(kind, resource, element, concept)
        return entries

    def _service_request(self, res: dict) -> None:
        """An order: its code, with the order's category codes as an attribute."""
        categories = [
            (c.get("system"), c["code"], c.get("display")) for cat in res.get("category") or [] for c in _codings(cat)
        ]
        for entry in self._count("order", res, "code", res.get("code")):
            for cat in categories:
                entry.add("categories", cat)

    def _diagnostic_report(self, res: dict) -> None:
        self._count("report", res, "code", res.get("code"))

    def _encounter(self, res: dict) -> None:
        """Class (a Coding), type and the two hospitalization codes of an encounter."""
        cls = res.get("class")
        if isinstance(cls, dict):
            self._count("encounter-class", res, "class", {"coding": [cls]})
        self._count_each("encounter-type", res, "type", res.get("type"))
        self._count_each("diagnosis", res, "reasonCode", res.get("reasonCode"))
        hosp = res.get("hospitalization")
        if isinstance(hosp, dict):
            self._count("admit-source", res, "hospitalization.admitSource", hosp.get("admitSource"))
            self._count(
                "discharge-disposition", res, "hospitalization.dischargeDisposition", hosp.get("dischargeDisposition")
            )

    def _related_person(self, res: dict) -> None:
        self._count_each("relationship", res, "relationship", res.get("relationship"))

    def _family_member_history(self, res: dict) -> None:
        self._count("relationship", res, "relationship", res.get("relationship"))
        for condition in res.get("condition") or []:
            if isinstance(condition, dict):
                self._count("family-history-condition", res, "condition.code", condition.get("code"))

    def _flag(self, res: dict) -> None:
        self._count("flag", res, "code", res.get("code"))

    def _coverage(self, res: dict) -> None:
        self._count("coverage-type", res, "type", res.get("type"))

    def _composition(self, res: dict) -> None:
        self._count("composition-type", res, "type", res.get("type"))

    def _medication_administration(self, res: dict) -> None:
        dosage = res.get("dosage")
        dosage = dosage if isinstance(dosage, dict) else {}
        route: dict[str, Any] = dosage["route"] if isinstance(dosage.get("route"), dict) else {}
        self._medication(res, "medicationCodeableConcept", route, dosage.get("dose"))
        self._count_each("diagnosis", res, "reasonCode", res.get("reasonCode"))
        self._count("route", res, "dosage.route", dosage.get("route"))
        self._count("body-site", res, "dosage.site", dosage.get("site"))

    # ---- catch-all: every other coded element and every unit -------------

    def _catch_all(self, res: dict) -> None:
        """List what the specific kinds did not: the other codings and the units.

        Walks the whole resource, extensions included. A CodeableConcept or a
        Coding at an element the specific handlers counted (``self._covered``)
        or at a fixed-value-set element (:data:`FIXED_VALUE_SET_ELEMENTS`) is
        skipped; every other one becomes a ``coded-element`` line at its FHIR
        path, and every Quantity with a code a ``unit`` line.
        """
        rtype = res.get("resourceType")
        if not rtype:
            return
        pid = self._patient(res)
        self._walk(res, rtype, rtype, pid)

    def _walk(self, node: Any, path: str, rtype: str, pid: int | None) -> None:
        """Recurse through ``node`` (a resource or a part of it) at element ``path``."""
        if isinstance(node, list):
            for item in node:
                self._walk(item, path, rtype, pid)
            return
        if not isinstance(node, dict):
            return
        if isinstance(node.get("coding"), list):
            self._catch_concept(node, path, rtype, pid)
            return
        if "value" in node and ("code" in node or "unit" in node):
            self._catch_quantity(node, path, rtype, pid)
            return
        # A bare Coding (``Encounter.class``, ``valueCoding``): a coded node that names its
        # code system. A ``code`` string without one is a plain code, not a Coding
        # (``DocumentReference.relatesTo.code``).
        if isinstance(node.get("code"), str) and ("system" in node or "display" in node) and "resourceType" not in node:
            self._catch_concept({"coding": [node]}, path, rtype, pid)
            return
        for key, value in node.items():
            if key in ("resourceType", "id", "url", "text", "contained") or not isinstance(value, (dict, list)):
                continue
            if key in ("extension", "modifierExtension"):
                for ext in value if isinstance(value, list) else []:
                    if isinstance(ext, dict):
                        seg = str(ext.get("url") or "").rstrip("/").rsplit("/", 1)[-1].lstrip("#")
                        self._walk(ext, f"{path}.{key}[{seg}]", rtype, pid)
                continue
            self._walk(value, f"{path}.{key.lstrip('_')}", rtype, pid)
        for contained in node.get("contained") or []:
            if isinstance(contained, dict) and contained.get("resourceType"):
                self._walk(contained, contained["resourceType"], rtype, pid)

    def _catch_concept(self, concept: dict, path: str, rtype: str, pid: int | None) -> None:
        if path in self._covered or path.rsplit(".", 1)[-1] in FIXED_VALUE_SET_ELEMENTS:
            return
        text = concept.get("text")
        seen: set[Key] = set()
        for coding in _codings(concept):
            key: Key = (CODED_ELEMENT_KIND, rtype, path, str(coding.get("system") or ""), str(coding["code"]), None)
            if key in seen:
                continue
            seen.add(key)
            entry = self._entries.get(key)
            if entry is None:
                entry = self._entries[key] = _Entry(key, coding.get("display") or None, text or None)
            entry.count += 1
            if pid is not None:
                entry.patients.add(pid)

    def _catch_quantity(self, quantity: dict, path: str, rtype: str, pid: int | None) -> None:
        code = quantity.get("code")
        if not code:
            return
        key: Key = (UNIT_KIND, rtype, path, str(quantity.get("system") or ""), str(code), None)
        entry = self._entries.get(key)
        if entry is None:
            entry = self._entries[key] = _Entry(key, quantity.get("unit") or None, None)
        entry.count += 1
        if pid is not None:
            entry.patients.add(pid)

    # ---- output --------------------------------------------------------

    def __len__(self) -> int:
        return len(self._entries)

    @staticmethod
    def _attr_value(name: str, value: Attr) -> Any:
        if name in ("value_types", "dose_units", "units"):
            return value[0]
        if name == "reference_ranges":
            low, high, unit, text, rtype, applies = value
            return _tidy(
                {"low": low, "high": high, "unit": unit, "text": text, "type": rtype, "applies_to": list(applies)}
            )
        if name == "components":
            return _tidy({"system": value[0], "code": value[1], "display": value[2], "unit": value[3]})
        if name == "route_coding":
            return _tidy({"system": value[0], "code": value[1], "display": value[2]})
        # specimens, co_coded, modalities, body_sites, categories, answers: (system, code, display)
        return _tidy({"system": value[0], "code": value[1], "display": value[2]})

    def lines(self) -> Iterator[dict[str, Any]]:
        """The catalog lines in a stable order (kind, system, code, route)."""
        for key in sorted(self._entries, key=lambda k: (k[0], k[3], k[4], k[5] or "", k[1], k[2])):
            entry = self._entries[key]
            kind, rtype, element, system, code, route = key
            line: dict[str, Any] = {
                "kind": kind,
                "resource": rtype,
                "element": element,
                "system": system,
                "code": code,
                "display": entry.display,
            }
            if entry.text and entry.text != entry.display:
                line["text"] = entry.text
            if kind == "medication":
                line["route"] = route
            if not self._release:
                line["count"] = entry.count
                line["patients"] = len(entry.patients)
            for name in sorted(entry.attrs):
                values = [self._attr_value(name, v) for v in entry.attrs[name]]
                line[name] = sorted(values, key=lambda v: json.dumps(v, sort_keys=True, ensure_ascii=False))
            yield line

    def write(self, path: str) -> int:
        """Write the catalog as NDJSON (one line per code) and return the line count."""
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        n = 0
        with open(path, "w", encoding="utf-8") as f:
            for line in self.lines():
                f.write(json.dumps(line, ensure_ascii=False) + "\n")
                n += 1
        return n


def catalog_path_for(fhir_output_dir: str) -> str:
    """``catalog/codes-used.ndjson`` next to the ``fhir_r4/`` directory."""
    parent = os.path.dirname(os.path.abspath(fhir_output_dir))
    return os.path.join(parent, CATALOG_DIRNAME, CATALOG_FILENAME)


def register_in_cif_metadata(cif_dir: str, catalog_path: str) -> None:
    """Record the catalog path (relative to the dataset root) in ``cif/metadata.json``.

    Soft-failure: a missing or unreadable metadata file is left alone, as for
    the other optional metadata readers of the export.
    """
    meta_path = os.path.join(cif_dir, "metadata.json")
    try:
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
        if not isinstance(meta, dict):
            return
        root = os.path.dirname(os.path.abspath(cif_dir))
        meta[METADATA_KEY] = os.path.relpath(os.path.abspath(catalog_path), root).replace(os.sep, "/")
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)
    except (OSError, json.JSONDecodeError):
        return
