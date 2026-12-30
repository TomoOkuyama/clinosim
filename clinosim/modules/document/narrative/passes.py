"""The narrative pass: it reads the structural CIF, builds the context of each encounter, runs a generator and writes
the narrative of each document to `narratives/<version>/documents/<encounter>/<doc_type>.json`.

Documents are visited in (document type, language) order; the template pass is the default and the LLM pass inherits
the same order.

Reads structural CIF, builds per-encounter NarrativeContext, runs the
generator, writes cif/narratives/<version>/documents/<enc>/<doc_type>.json.

Walk order contract: (doc_type, language) group serial. LLMNarrativePass
inherits this base and gains Bedrock prompt cache friendliness
automatically.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
from abc import ABC, abstractmethod
from collections.abc import Collection, Iterable, Mapping
from dataclasses import asdict
from datetime import UTC, datetime
from functools import lru_cache
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from clinosim.modules.llm_service.engine import LLMService

from clinosim import log as sim_log
from clinosim.countries import country_slot, lang_for
from clinosim.country_profile import country_profile
from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.modules.clinical_course.complications import complication_names, normalized_complications
from clinosim.modules.document import specs_for_country
from clinosim.modules.document.narrative.context import (
    _build_newborn_workup,
    _build_safety_skips,
    _delivery_extension,
    build_devices,
    build_prior_safety_holds,
    encounter_microbiology,
    icu_transfer_day,
    visit_reason_fields,
)
from clinosim.modules.document.narrative.fact_extractor import extract_all_facts
from clinosim.modules.document.narrative.registry import DocumentTypeSpec
from clinosim.modules.document.narrative.scenario_spine import build_narrative_spine
from clinosim.modules.document.narrative.section_extractor import extract_for_composition
from clinosim.modules.document.narrative.template_generator import TemplateNarrativeGenerator
from clinosim.modules.observation.engine import reported_lab_results
from clinosim.timeutil import parse_iso_datetime
from clinosim.types.clinical import (
    ClinicalDocumentNarrative,
    NarrativeVersionManifest,
)
from clinosim.types.document import LLM_GENERATOR_PREFIX, NarrativeContext, NarrativeGenerator, NarrativeOutput

logger = logging.getLogger(__name__)

# Documents that cite the latest earlier lab of a chronic problem (Issue #3273).
_PRIOR_LAB_DOCUMENTS = frozenset({"outpatient_soap", "admission_hp"})
_PRIOR_PROCEDURE_DOCUMENTS = frozenset({"operative_note"})


def _naive(value: Any) -> datetime | None:
    """``parse_iso_datetime`` with the tzinfo dropped, so mixed values compare."""
    dt = parse_iso_datetime(value)
    return dt.replace(tzinfo=None) if dt is not None else None


def scope_record_to_encounter(patient_dict: dict[str, Any], encounter_dict: Any) -> dict[str, Any]:
    """The record as seen from one of its encounters (Issue #2869).

    A structural record's measurement lists (vitals, lab results, orders,
    administrations, procedures, rehab sessions, the closing prescription)
    belong to the record's own encounter, ``encounters[0]``. An encounter
    appended to the record later — the vaccination visit the immunization
    enricher adds to the patient's first record (``ENC-VAX-*``) — shares the
    record but none of those measurements: its note must not print the
    triage vitals or the prescription of the visit that hosts it.

    For the record's own encounter the record is returned unchanged. For any
    other encounter a shallow copy is returned in which every list keeps only
    the entries of that encounter: by ``encounter_id`` where the entry has
    one (orders, procedures, rehab sessions; administrations through their
    order), otherwise by a timestamp inside the encounter period (vitals,
    lab results, the prescription's issue date). A zero-length visit thus
    keeps only what was measured at its own instant — usually nothing.
    """
    encounters = patient_dict.get("encounters") or []
    primary_id = str(_o(encounters[0], "encounter_id", "") or "") if encounters else ""
    enc_id = str(_o(encounter_dict, "encounter_id", "") or "")
    if not enc_id:
        return patient_dict
    if enc_id == primary_id:
        return _without_companion_vitals(patient_dict, encounters)

    start = _naive(_o(encounter_dict, "admission_datetime", None))
    end = _naive(_o(encounter_dict, "discharge_datetime", None)) or start

    def _is_within(value: Any) -> bool:
        ts = _naive(value)
        return ts is not None and start is not None and end is not None and start <= ts <= end

    def _own(key: str) -> list[Any]:
        return [x for x in (patient_dict.get(key) or []) if str(_o(x, "encounter_id", "") or "") == enc_id]

    scoped = dict(patient_dict)
    scoped["vital_signs"] = [
        v for v in (patient_dict.get("vital_signs") or []) if _is_within(_o(v, "recorded_datetime", None))
    ]
    scoped["lab_results"] = [
        r for r in (patient_dict.get("lab_results") or []) if _is_within(_o(r, "result_datetime", None))
    ]
    scoped["orders"] = _own("orders")
    order_ids = {str(_o(o, "order_id", "") or "") for o in scoped["orders"]}
    scoped["medication_administrations"] = [
        m
        for m in (patient_dict.get("medication_administrations") or [])
        if str(_o(m, "order_id", "") or "") in order_ids
    ]
    scoped["procedures"] = _own("procedures")
    scoped["rehab_sessions"] = _own("rehab_sessions")
    rx = patient_dict.get("discharge_prescription") or None
    scoped["discharge_prescription"] = rx if rx is not None and _is_within(_o(rx, "issue_datetime", None)) else None
    return scoped


def _without_companion_vitals(patient_dict: dict[str, Any], encounters: list[Any]) -> dict[str, Any]:
    """The record seen from its own encounter, minus the vital signs of the
    visits appended to it (Issue #3464): the pre-vaccination check of an
    ``ENC-VAX-*`` visit is that visit's, not the hosting encounter's, so it
    must not appear in the hosting note or its measurement counts. The record
    is returned unchanged when no vital falls in an appended visit."""

    def _period(enc: Any) -> tuple[Any, Any]:
        start = _naive(_o(enc, "admission_datetime", None))
        return start, _naive(_o(enc, "discharge_datetime", None)) or start

    def _is_in(period: tuple[Any, Any], ts: Any) -> bool:
        return ts is not None and period[0] is not None and period[0] <= ts <= period[1]

    own = _period(encounters[0])
    others = [_period(e) for e in encounters[1:]]
    vitals = patient_dict.get("vital_signs") or []
    kept = [
        v
        for v in vitals
        if (ts := _naive(_o(v, "recorded_datetime", None))) is None
        or _is_in(own, ts)
        or not any(_is_in(p, ts) for p in others)
    ]
    if len(kept) == len(vitals):
        return patient_dict
    return {**patient_dict, "vital_signs": kept}


@lru_cache(maxsize=4)
def _record_names_by_head(structural_dir: str, mtime_ns: int) -> dict[str, tuple[str, ...]]:
    """The structural record file names of ``structural_dir``, grouped by the
    ``ENC-<patient_id>`` head of ``ENC-<patient_id>-<first encounter>.json``.

    Listed once per directory state (``mtime_ns`` is part of the key, so a
    record written later is seen): listing the directory for every document
    made the narrative pass quadratic in the cohort size.
    """
    del mtime_ns  # cache key only
    return _by_head(os.listdir(structural_dir))


def _by_head(names: Iterable[str]) -> dict[str, tuple[str, ...]]:
    """The record file ``names`` in sorted order, grouped by their head."""
    grouped: dict[str, list[str]] = {}
    for name in sorted(names):
        if not name.endswith(".json"):
            continue
        head, sep, tail = name[: -len(".json")].rpartition("-")
        if sep and tail:
            grouped.setdefault(head, []).append(name)
    return {head: tuple(names) for head, names in grouped.items()}


class _PatientRecordCache:
    """Parsed structural records of the patients a narrative pass is walking.

    One entry per ``(structural_dir, ENC-<patient_id> head)`` holding every
    record file of that patient as ``(file name, parsed dict)``. The pass walks
    the files in name order, so a patient's records are requested one after
    the other: only the most recent ``max_patients`` patients are kept (memory
    stays bounded by a few patients, never the cohort). Issue #4755.

    The parsed dicts are shared between callers and must be treated as
    read-only. Created per pass (``run``), so a record rewritten between two
    passes is read afresh.

    With ``extracts`` (by record key) nothing is read: they stand for the files of the patients' records, whose
    directory then may hold the narrated records only (Issue #5273).
    """

    def __init__(self, max_patients: int = 16, extracts: Mapping[str, dict[str, Any]] | None = None) -> None:
        self._max = max_patients
        self._extracts = extracts or {}
        self._extract_names = None if extracts is None else _by_head(f"{key}.json" for key in extracts)
        self._entries: dict[tuple[str, str], list[tuple[str, dict[str, Any]]]] = {}
        self._lock = threading.Lock()

    def records(self, structural_dir: str, head: str) -> list[tuple[str, dict[str, Any]]]:
        """``(file name, record)`` of every record of the patient whose file names begin with ``head``."""
        if self._extract_names is not None:
            return [(n, self._extracts[n[: -len(".json")]]) for n in self._extract_names.get(head, ())]
        names = _record_names_by_head(structural_dir, os.stat(structural_dir).st_mtime_ns).get(head, ())
        key = (structural_dir, head)
        with self._lock:
            found = self._entries.get(key)
            if found is None:
                found = []
                for name in names:
                    try:
                        with open(os.path.join(structural_dir, name), encoding="utf-8") as f:
                            parsed = json.load(f)
                    except (OSError, ValueError):
                        continue
                    if isinstance(parsed, dict):
                        found.append((name, parsed))
                while len(self._entries) >= self._max:
                    del self._entries[next(iter(self._entries))]
                self._entries[key] = found
            return found


class NarrativePass(ABC):
    """Stage 2 base class: read structural CIF → write narrative-tree CIF.

    Walk order is (spec, language, patient) — LLMNarrativePass groups
    by (doc_type, language) to maximize Bedrock prompt cache hits.

    N-1: the content generator is constructor-injected as a
    ``NarrativeGenerator`` (Protocol in ``clinosim/types/document.py``); the
    base ``_generate`` delegates to it. Subclasses supply the generator and
    the manifest identity via ``_generator_name``.
    """

    def __init__(
        self,
        cif_dir: str,
        version_id: str,
        country: str,
        tasks: list[str] | None = None,
        rng_seed: int = 42,
        *,
        generator: NarrativeGenerator,
        patient_filter: str | None = None,
        concurrency: int = 1,
        patients: Collection[str] | None = None,
        records: Collection[str] | None = None,
        extracts: Mapping[str, dict[str, Any]] | None = None,
    ):
        self.cif_dir = cif_dir
        # With a set of patient ids, only their records are narrated; their documents are those of a full pass.
        self.patients = None if patients is None else frozenset(patients)
        # With a set of record keys, only those records are narrated: what a resume writes again (Issue #5292).
        self.records = None if records is None else frozenset(records)
        # The extracts of all the patients' records by record key; without them the notes read the record files.
        self.extracts = extracts
        # What each narrated record adds to the manifest's totals, by record key, filled by ``run``. Per record,
        # not per patient, so that a resume which regenerates some of a patient's records keeps the rest's counts
        # from the ledger (docs/reference/incremental-generation.md).
        self.record_counts: dict[str, dict[str, Any]] = {}
        self.version_id = version_id
        self.country = country
        self.tasks_filter = set(tasks) if tasks else None
        self.rng_seed = rng_seed
        self.generator = generator
        # Optional regex over patient filename stem OR patient_id — remote
        # per-patient iteration support. Compiled here so an invalid regex
        # fails loud at construction, not mid-walk.
        self.patient_filter = patient_filter or ""
        self._patient_filter_re: re.Pattern[str] | None = re.compile(patient_filter) if patient_filter else None
        # N narrate worker threads to run generator.generate() concurrently.
        # concurrency=1 (default) preserves the original sequential walk
        # byte-for-byte; concurrency>1 requires thread-safe caches +
        # generator counters (both provisioned in the s88j vLLM chain).
        self.concurrency = max(1, int(concurrency))
        # Issue #819 follow-up: load hospital roster so template
        # renderers can substitute raw staff-ids (`DR-CA-002`) with the
        # practitioner's actual name + role suffix (`加瀬 幸男 医師`)
        # BEFORE the text reaches the LLM. Without this the LLM saw raw
        # ids in the template narrative and preserved them into the
        # output — my PR #828 caught them at Composition FHIR-emit time
        # but DocumentReference attachments (Progress Notes, Nursing
        # Records, ED Notes etc.) were untouched (68% leak in the
        # deploy). Loading here (once per pass) keeps the per-doc
        # ctx construction O(1) lookup.
        self.roster_map: dict[str, dict] = self._load_roster()
        # Perf (2026-10-17): dedupe `os.makedirs(enc_dir, exist_ok=True)`
        # across stubs that share an encounter. Populated by ``_write``.
        self._created_narrative_dirs: set[str] = set()

    def _load_roster(self) -> dict[str, dict]:
        """Read ``hospital.json`` and return ``{staff_id: staff_dict}``.

        Silent empty dict when hospital.json is missing or malformed —
        template renderers then fall back to raw ids (pre-fix behaviour).
        Never raises: narrative generation must not fail because the
        roster file is absent (unit tests, offline runs).
        """
        import json as _json
        import os as _os

        path = _os.path.join(self.cif_dir, "hospital.json")
        if not _os.path.exists(path):
            return {}
        try:
            with open(path, encoding="utf-8") as fh:
                d = _json.load(fh)
            return {s.get("staff_id", ""): s for s in (d.get("staff") or []) if s.get("staff_id")}
        except Exception:  # noqa: BLE001 — narrative must not fail on roster load
            return {}

    def run(self) -> NarrativeVersionManifest:
        """Write the narrative of every structural document of the country's CIF directory, group by group, and
        return the
        manifest of the narrative version.

        The documents are visited in (document type, language) order; each result is written to
        `narratives/<version>/documents/<encounter>/`.
        """
        specs = specs_for_country(self.country)
        if self.tasks_filter:
            specs = [s for s in specs if s.type_key in self.tasks_filter]

        structural_dir = os.path.join(self.cif_dir, "structural", "patients")
        narrative_dir = os.path.join(self.cif_dir, "narratives", self.version_id, "documents")
        os.makedirs(narrative_dir, exist_ok=True)

        doc_counts: dict[str, int] = {}
        languages_used: set[str] = set()
        encounters_touched: set[str] = set()

        # ★ Bedrock cache walk order: (doc_type, language) group serial
        patient_files = sorted(f for f in os.listdir(structural_dir) if f.endswith(".json"))
        if self._patient_filter_re is not None:
            patient_files = self._apply_patient_filter(structural_dir, patient_files)
        if self.patients is not None:
            patient_files = [f for f in patient_files if self._patient_of(structural_dir, f) in self.patients]
        if self.records is not None:
            patient_files = [f for f in patient_files if f[: -len(".json")] in self.records]

        # Work plan: PATIENT-FIRST dispatch (perf fix 2026-10-17).
        #
        # Pre-fix the unit list was ``(spec, language, pf)`` iterated
        # spec-major, which meant each patient's structural JSON was
        # opened + parsed ``len(specs) * len(languages)`` times per
        # run (13-26x redundant I/O). The ``encounters_by_id`` dict
        # was also rebuilt that many times, and the empirically-
        # measured super-linearity on p=10000 5-year (narrative pass
        # 10x slower for 5x more data) traced here first.
        #
        # Grouping units by patient collapses patient JSON load +
        # ``encounters_by_id`` build to once per patient, and lets
        # per-encounter ``_build_context`` reuse across all specs that
        # touch the same encounter (via the per-patient ``ctx_cache``).
        #
        # Byte-identity: each stub writes to its own unique file
        # (``_write`` paths include encounter_id + stub key), so
        # dispatch order does not affect any single output file.
        # Manifest counters (encounter_count / document_count /
        # document_counts_by_type / languages_used / encounters_
        # touched) are all order-independent (``sum`` + ``set``).
        # Fingerprint-verified byte-identical.
        total_units = sum(
            1 for _spec in specs for _language in self._languages_for_spec(_spec) for _pf in patient_files
        )
        specs_x_lang: list[tuple[DocumentTypeSpec, str]] = [
            (spec, language) for spec in specs for language in self._languages_for_spec(spec)
        ]

        # Issue #4755: a patient's record files are parsed once per pass, not
        # once per document context.
        record_cache = _PatientRecordCache(extracts=self.extracts)

        def _run_patient(
            pf: str,
            specs_x_lang_subset: list[tuple[DocumentTypeSpec, str]] | None = None,
        ) -> list[dict[str, Any]]:
            """Process every (spec, language) tuple for one patient.

            Patient JSON load + ``encounters_by_id`` build happen once
            per call (patient-first path = full specs_x_lang;
            spec-first path = one-element subset, Bedrock-cache
            contract). The per-encounter ``_build_context`` cache is
            per-(encounter, spec, language) — different specs produce
            different ctx views, so the cache key must include the spec.
            """
            iter_specs_x_lang = specs_x_lang_subset if specs_x_lang_subset is not None else specs_x_lang
            with open(os.path.join(structural_dir, pf), encoding="utf-8") as f:
                patient_dict = json.load(f)
            encounters = patient_dict.get("encounters") or []
            primary_encounter = encounters[0] if encounters else {}
            # Issue #1237: index encounters by encounter_id so each stub
            # can bind to its OWN encounter's context. Built once per
            # patient (previously once per unit = up to 26x redundant).
            encounters_by_id: dict[str, dict[str, Any]] = {}
            for enc in encounters:
                _eid = enc.get("encounter_id", "") if isinstance(enc, dict) else ""
                if _eid:
                    encounters_by_id[_eid] = enc
            # Per-(encounter, spec, lang) context cache. Lives for the
            # duration of this patient's full dispatch (across all
            # specs). Reuses across stubs that share an encounter
            # (e.g. the 3 daily_3shift stubs for one hospital day).
            ctx_cache: dict[tuple[str, str, str], Any] = {}
            results: list[dict[str, Any]] = []
            prior_labs: list[list[Any]] = []

            def _prior_labs() -> list[Any]:
                # Issue #3273: the lab results of the patient's other
                # encounters, read once per patient and only for a document
                # that cites a stage.
                if not prior_labs:
                    prior_labs.append(self._patient_prior_labs(structural_dir, pf, record_cache))
                return prior_labs[0]

            prior_procedures: list[list[Any]] = []

            def _prior_procedures() -> list[Any]:
                # Issue #3549: the procedures of the patient's other records
                # and of the other encounters of this one, read once per
                # patient and only for the operative note.
                if not prior_procedures:
                    found = list(patient_dict.get("procedures") or [])
                    for other in self._patient_record_files(structural_dir, pf, record_cache):
                        found.extend(other.get("procedures") or [])
                    prior_procedures.append(found)
                return prior_procedures[0]

            interval_encounters: list[list[dict[str, Any]]] = []

            def _interval_encounters() -> list[dict[str, Any]]:
                # Issue #3407: the patient's other encounters, read once per
                # patient and only for the outpatient SOAP note.
                if not interval_encounters:
                    interval_encounters.append(
                        self._patient_other_encounters(structural_dir, pf, patient_dict, record_cache)
                    )
                return interval_encounters[0]

            for spec, language in iter_specs_x_lang:
                if not self._spec_applies(spec, patient_dict):
                    continue
                stubs = self._find_matching_stubs(patient_dict, spec)
                if not stubs:
                    continue

                def _ctx_for(stub_encounter_id: str, _spec=spec, _lang=language) -> tuple[Any, dict[str, Any], str]:
                    """Return ``(ctx, encounter_dict, encounter_id)`` for a stub."""
                    enc = encounters_by_id.get(stub_encounter_id) or primary_encounter
                    enc_id = enc.get("encounter_id", "") if isinstance(enc, dict) else ""
                    cache_key = (enc_id or "__primary__", _spec.type_key, _lang)
                    _cached = ctx_cache.get(cache_key)
                    if _cached is None:
                        _cached = self._build_context(patient_dict, enc, _spec, _lang)
                        if _spec.type_key in _PRIOR_LAB_DOCUMENTS:
                            _cached.prior_lab_results = _prior_labs()
                        if _spec.type_key in _PRIOR_PROCEDURE_DOCUMENTS:
                            _cached.prior_procedures = _prior_procedures()
                        if _spec.type_key == "outpatient_soap":
                            _cached.interval_encounters = _interval_encounters()
                        ctx_cache[cache_key] = _cached
                    return _cached, enc, enc_id

                previous_authored = self._previous_authored_times(stubs)
                for stub_index, stub in enumerate(stubs):
                    _stub_enc_id = str(stub.get("encounter_id", "") or "")
                    ctx, encounter_dict, encounter_id = _ctx_for(_stub_enc_id)
                    # Issue #3677: the ctx is cached per encounter and type, so set it per stub.
                    ctx.previous_authored_datetime = previous_authored[stub_index]
                    # Per-stub shift key (daily_3shift stubs carry
                    # "night"/"day"/"evening"; all other stubs "").
                    ctx.shift = str(stub.get("shift", "") or "")
                    ctx.authored_datetime = parse_iso_datetime(stub.get("authored_datetime"), lenient=True)
                    ctx.author_practitioner_id = str(stub.get("author_practitioner_id", "") or "")
                    # Per-stub hospital day. Daily notes previously all
                    # rendered as day 0 because ctx was built once per
                    # patient with day_index=0.
                    ctx.day_index = self._stub_day_index(stub, encounter_dict)
                    # Issue #992: per-Procedure docs (procedure_note /
                    # operative_note) carry ``related_procedure_id`` on
                    # the stub; propagate to the ctx so ``_build_pn_*``
                    # / ``_build_op_*`` builders can look up the
                    # specific Procedure out of ``ctx.procedures``.
                    ctx.related_procedure_id = str(stub.get("related_procedure_id", "") or "")
                    output = self._generate(ctx, spec)
                    wrapper = self._output_to_wrapper(
                        output,
                        generator=self._generator_name(),
                        generated_at=self._document_timestamp(stub, encounter_dict),
                    )
                    results.append(
                        {
                            "patient_id": str((patient_dict.get("patient") or {}).get("patient_id") or ""),
                            "record_key": os.path.splitext(pf)[0],
                            "spec_key": spec.type_key,
                            "language": language,
                            "encounter_id": encounter_id,
                            "stub": stub,
                            "wrapper": wrapper,
                            "spec": spec,
                        }
                    )
            return results

        # Dispatch: serial or parallel over patients (not units).
        # Observability: the narrative pass is otherwise a 20+ minute
        # silent gap in ``simulator.log`` on p=10000 5-year runs.
        # Emit a stdout print + sim_log event every ``_progress_every``
        # patients. Cadence target ~1 % of patients, floored to 100.
        import time as _time

        total_patients = len(patient_files)
        _progress_every = max(100, total_patients // 100)
        _t0 = _time.perf_counter()
        print(
            f"  Narrative pass: {total_units} units "
            f"({len(specs)} doc specs × {total_patients} patients × languages)...",
            flush=True,
        )
        sim_log.info(
            "narrative_pass",
            "narrative_pass_start",
            total_units=total_units,
            doc_specs=len(specs),
            patients=total_patients,
            concurrency=self.concurrency,
        )

        def _emit_progress(done: int) -> None:
            if done == total_patients or (done > 0 and done % _progress_every == 0):
                elapsed = _time.perf_counter() - _t0
                pct = (done / total_patients * 100.0) if total_patients else 100.0
                print(
                    f"  Narrative pass: {done}/{total_patients} patients ({pct:.1f}%, {elapsed:.0f}s elapsed)...",
                    flush=True,
                )
                sim_log.info(
                    "narrative_pass",
                    "narrative_pass_progress",
                    processed_patients=done,
                    total_patients=total_patients,
                    elapsed_s=round(elapsed, 3),
                )

        patient_results: list[list[dict[str, Any]]] = []
        if self._prefers_patient_first_walk():
            # Patient-first dispatch (perf fix #1682, 10× faster per
            # unit): loads each patient JSON + builds encounters_by_id
            # exactly once. Chosen by Template pass where cross-request
            # LLM prompt caching does not apply.
            if self.concurrency <= 1:
                for idx, pf in enumerate(patient_files, start=1):
                    patient_results.append(_run_patient(pf))
                    _emit_progress(idx)
            else:
                from concurrent.futures import ThreadPoolExecutor

                with ThreadPoolExecutor(max_workers=self.concurrency) as pool:
                    for idx, p_result in enumerate(pool.map(_run_patient, patient_files), start=1):
                        patient_results.append(p_result)
                        _emit_progress(idx)
        else:
            # Spec-first dispatch (AD-65 Bedrock cache contract): all
            # ``(spec, language)`` calls for the same group run
            # contiguously so Bedrock cross-request prompt caching can
            # hit. Chosen by LLM pass. Pays the ``patient_dict`` reload
            # cost (len(specs) × len(languages) extra loads per patient)
            # but keeps the cross-request cache hit rate high — the LLM
            # path's dominant cost is model inference, not JSON parsing.
            for spec_i, (spec, language) in enumerate(specs_x_lang, start=1):
                subset = [(spec, language)]
                for pf in patient_files:
                    patient_results.append(_run_patient(pf, subset))
                _emit_progress(spec_i * len(patient_files) // len(specs_x_lang) if specs_x_lang else 0)

        sim_log.info(
            "narrative_pass",
            "narrative_pass_end",
            total_units=total_units,
            processed_patients=total_patients,
            elapsed_s=round(_time.perf_counter() - _t0, 3),
        )

        for results in patient_results:
            for r in results:
                self._write(narrative_dir, r["encounter_id"], r["stub"], r["wrapper"], r["spec"])
                doc_counts[r["spec_key"]] = doc_counts.get(r["spec_key"], 0) + 1
                languages_used.add(r["language"])
                encounters_touched.add(r["encounter_id"])
                self._count_document(r)

        manifest = NarrativeVersionManifest(
            version_id=self.version_id,
            generator=self._generator_name(),
            generator_config=self._generator_config(),
            generated_at=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            encounter_count=len(encounters_touched),
            document_count=sum(doc_counts.values()),
            document_counts_by_type=doc_counts,
            doc_types_enabled=sorted(doc_counts.keys()),
            languages_used=sorted(languages_used),
            llm_cost_report=self._llm_cost_report(),
            patient_filter=self.patient_filter,
            partial=bool(self.patient_filter),
        )
        manifest_path = os.path.join(self.cif_dir, "narratives", self.version_id, "manifest.json")
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(asdict(manifest), f, indent=2, ensure_ascii=False)
        return manifest

    def _patient_of(self, structural_dir: str, filename: str) -> str:
        """The patient id of the record file ``filename``."""
        with open(os.path.join(structural_dir, filename), encoding="utf-8") as f:
            return str((json.load(f).get("patient") or {}).get("patient_id") or "")

    def _count_document(self, result: dict[str, Any]) -> None:
        """Add one written document to its record's share of the manifest totals."""
        own = self.record_counts.setdefault(
            result["record_key"],
            {"patient_id": result["patient_id"], "documents": {}, "languages": set(), "encounters": set()},
        )
        own["documents"][result["spec_key"]] = own["documents"].get(result["spec_key"], 0) + 1
        own["languages"].add(result["language"])
        own["encounters"].add(result["encounter_id"])

    def _apply_patient_filter(self, structural_dir: str, patient_files: list[str]) -> list[str]:
        """Keep files whose stem OR patient_id matches ``patient_filter``.

        One extra JSON read per patient, only when a filter is set (the
        default None path costs nothing). Order is preserved (sorted input →
        sorted output) so the walk stays deterministic and any selected
        patient's output is byte-identical to the unfiltered run (AD-16).
        """
        assert self._patient_filter_re is not None
        selected: list[str] = []
        for pf in patient_files:
            stem = pf[: -len(".json")]
            if self._patient_filter_re.search(stem):
                selected.append(pf)
                continue
            with open(os.path.join(structural_dir, pf), encoding="utf-8") as f:
                patient_dict = json.load(f)
            patient_id = str(_o(patient_dict.get("patient") or {}, "patient_id", "") or "")
            if patient_id and self._patient_filter_re.search(patient_id):
                selected.append(pf)
        return selected

    def _generate(self, ctx: NarrativeContext, spec: DocumentTypeSpec) -> NarrativeOutput:
        """Default: delegate to the injected NarrativeGenerator (N-1)."""
        return self.generator.generate(ctx, spec)

    @abstractmethod
    def _generator_name(self) -> str: ...

    def _generator_config(self) -> dict[str, Any]:
        return {}

    def _prefers_patient_first_walk(self) -> bool:
        """Walk-order preference.

        - ``False`` (default): spec-first order, i.e. all patients for
          ``(spec_A, lang)`` run before any ``(spec_B, lang)`` call.
          Preserves the AD-65 Bedrock cross-request prompt-cache
          contract — same ``(doc_type, language)`` group runs
          contiguously so the LLM's prompt prefix (identical for every
          call in a group) stays cached. The ``LLMNarrativePass``
          inherits this default.
        - ``True``: patient-first order, i.e. all specs for one patient
          run before moving to the next patient. Loads each patient
          JSON once per run instead of ``len(specs) × len(languages)``
          times = ~10× faster per unit for p=10000 5-year. Chosen by
          the ``TemplateNarrativePass`` where cross-request LLM prompt
          caching does not apply (zero LLM calls).

        Hook; subclasses override via a tiny ``return True`` body.
        """
        return False

    def _llm_cost_report(self) -> dict[str, Any]:
        """Manifest ``llm_cost_report`` hook — overridden by LLMNarrativePass.

        Base returns ``{}`` so the template path manifest stays byte-identical.
        """
        return {}

    def _languages_for_spec(self, spec: DocumentTypeSpec) -> list[str]:
        # US → en, JP → ja. Kept as a hook so future bilingual output can
        # yield multiple language codes per spec.
        return [lang_for(self.country)]

    def _spec_applies(self, spec: DocumentTypeSpec, patient_dict: dict[str, Any]) -> bool:
        allowed = getattr(spec, "encounter_types_supported", ()) or ()
        if not allowed:
            return True
        raw = (patient_dict.get("encounters") or [{}])[0].get("encounter_type", "") or ""
        # write_cif serializes EncounterType as a plain string ("inpatient");
        # some test fixtures use the pre-serialization enum shape {"value": "inpatient"}.
        enc_type = raw.get("value", "") if isinstance(raw, dict) else raw
        if enc_type in allowed:
            return True
        # N-3 Phase B: an IMP record can carry ED-companion stubs
        # (encounter_id=`{IMP}-ED`, spec.type_key = ed_note / ed_triage_note)
        # dispatched by document_enricher for via-ED admissions. Those stubs
        # exist on an `inpatient` patient_dict but their spec is
        # `encounter_types_supported=[emergency]`. Fall back to a per-stub
        # existence check so the narrate pass processes them instead of
        # silently dropping every ED-companion doc as `spec does not apply`.
        docs = patient_dict.get("documents") or []
        for d in docs:
            if d.get("task_type") == spec.type_key:
                return True
        return False

    def _build_context(
        self,
        patient_dict: dict[str, Any],
        encounter_dict: dict[str, Any],
        spec: DocumentTypeSpec,
        language: str,
    ) -> NarrativeContext:
        """Assemble the per-patient NarrativeContext from real structural CIF keys.

        Every field is wired to the actual structural JSON schema
        (``vital_signs`` / ``medication_administrations`` +
        ``discharge_prescription`` / ``clinical_diagnosis`` /
        ``patient.allergies`` / ``encounter.severity`` /
        ``encounter.clinical_course_archetype``). Older CIF JSON without
        these fields degrades to the historical defaults (""/[]/None) —
        never raise.

        ``day_index`` is a per-stub value: ``run()`` overrides it per stub
        (mirroring ``ctx.shift``) via ``_stub_day_index``; the value set here
        is only the day-0 base.

        Issue #2869: the record's measurement lists are first scoped to
        ``encounter_dict`` (``scope_record_to_encounter``), so a note of a
        visit appended to the record prints only that visit's own data.
        """
        from clinosim.modules.document import DocumentType

        patient_dict = scope_record_to_encounter(patient_dict, encounter_dict)
        condition_event = patient_dict.get("condition_event") or {}
        disease_protocol = self._resolve_disease_protocol(condition_event)
        encounter_protocol = self._resolve_encounter_protocol(condition_event)
        archetype = str(encounter_dict.get("clinical_course_archetype", "") or "")
        clinical_diagnosis = patient_dict.get("clinical_diagnosis") or None

        ctx = NarrativeContext(
            patient=patient_dict.get("patient"),
            encounter=encounter_dict,
            encounter_type=encounter_dict.get("encounter_type"),
            disease_protocol=disease_protocol,
            encounter_protocol=encounter_protocol,
            clinical_course_archetype=archetype,
            severity=str(encounter_dict.get("severity", "") or ""),
            day_index=0,
            los_days=self._compute_los_days(patient_dict, encounter_dict),
            vitals=patient_dict.get("vital_signs", []) or [],
            # Issue #3011: values in the country's reporting unit.
            lab_results=reported_lab_results(patient_dict.get("lab_results", []) or [], self.country),
            medications=self._collect_medications(patient_dict),
            discharge_medications=self._collect_discharge_medications(patient_dict),
            diagnoses=[clinical_diagnosis] if clinical_diagnosis else [],
            procedures=patient_dict.get("procedures", []) or [],
            rehab_sessions=self._parse_rehab_sessions(patient_dict.get("rehab_sessions", []) or []),
            allergies=_o(patient_dict.get("patient") or {}, "allergies", []) or [],
            document_type=DocumentType(spec.type_key),
            target_lang=language,
            locale=country_slot(self.country),
            # Phase 1a: on-disk CIF now carries structured dict entries;
            # project to bare names so ctx.complications_occurred stays a
            # ``list[str]`` for the existing template consumers. The
            # dict-carrying twin ``complications_events`` (Phase 1b) is
            # populated in parallel for the LLM prompt path.
            complications_occurred=complication_names(patient_dict.get("complications_occurred", []) or []),
            complications_events=normalized_complications(patient_dict.get("complications_occurred", []) or []),
            # Issue #848: intra-admission new-disease working diagnoses
            # (populated by engine._merge_disease_into_active_encounter
            # when a life event fires for an already-admitted patient).
            # Consumed by template renderers to emit onset-day-aware
            # complication phrases; LLM narrative passes surface the same
            # onset-day context in the prompt via _build_extra_context.
            working_diagnoses=list((clinical_diagnosis or {}).get("working_diagnoses", []) or []),
            adl_assessments=list(patient_dict.get("adl_assessments", []) or []),
            nursing_risk_assessments=list(patient_dict.get("nursing_risk_assessments", []) or []),
            intake_output_records=list(patient_dict.get("intake_output_records", []) or []),
            # Issue #819 follow-up: propagate the pass-level roster so
            # template renderers can substitute staff-ids → names before
            # the text reaches the LLM.
            roster_map=self.roster_map,
            # Issue #981 — expose the encounter's orders (per-encounter
            # CIF file already filters to one encounter) so `build_ed_workup`
            # can enumerate labs / imaging actually placed in the ED.
            orders=list(patient_dict.get("orders", []) or []),
            # Issue #982 — expose family_history for the narrative walker
            # (was previously ignored → 100% "特記家族歴なし" placeholder).
            family_history=list(patient_dict.get("family_history", []) or []),
            # Issues #1431, #1432 — the ``context.build_narrative_context``
            # factory wires ``safety_skips`` (drug_safety avoidance log,
            # #1066) and ``newborn_workup`` (neonatal Apgar/CCHD/screen
            # projection, #1404) but is only used by unit tests. The
            # production factory (this one) had drifted and silently
            # omitted both, so every entry / projection dropped between
            # CIF and rendered narrative. Delegate to the same helpers
            # here so the two factories stay in lockstep.
            safety_skips=_build_safety_skips(patient_dict.get("patient"), encounter_dict),
            prior_safety_holds=build_prior_safety_holds(
                patient_dict.get("patient"), encounter_dict, patient_dict.get("encounters", []) or []
            ),
            newborn_workup=_build_newborn_workup(patient_dict, patient_dict.get("patient")),
            # Issues #3661, #3663: the structured delivery facts of a mother's
            # record (``extensions["delivery"]``).
            delivery=_delivery_extension(patient_dict),
            # Issue #2995: the home medications at admission (admission H&P);
            # the same field the ``build_narrative_context`` factory reads.
            home_medications_at_admission=patient_dict.get("home_medications_at_admission"),
            # Issue #3256: code status and ICU transfer (death summary).
            principal_disease_id=self._principal_disease_id(condition_event),
            co_disease_ids=self._co_disease_ids(condition_event),
            code_status=str(patient_dict.get("code_status", "") or ""),
            icu_transferred=bool(patient_dict.get("icu_transferred", False)),
            icu_transferred_day=icu_transfer_day(patient_dict.get("icu_transferred_day")),
            icu_discharge_day=icu_transfer_day(patient_dict.get("icu_discharge_day")),
            # Issues #3249 / #3252: the visit kind, the vaccines given and the
            # imaging studies of this encounter (outpatient SOAP).
            **visit_reason_fields(patient_dict, encounter_dict),
            # Issue #3268: the encounter's culture results.
            microbiology=encounter_microbiology(patient_dict, encounter_dict),
            devices=build_devices(patient_dict, encounter_dict),
            # Issue #3246: readmission (H&P HPI and discharge summary).
            is_readmission=bool(patient_dict.get("is_readmission", False)),
            readmission_number=int(patient_dict.get("readmission_number", 0) or 0),
            # Issue #4764: the earlier stroke of a recurrent one.
            prior_stroke=dict((patient_dict.get("extensions") or {}).get("prior_stroke") or {}),
        )
        ctx.narrative_spine = build_narrative_spine(
            disease_protocol,
            encounter_protocol,
            archetype,
        )
        ctx.materialized_facts = extract_all_facts(patient_dict, encounter_dict, ctx)
        if spec.format_type.value == "composition":
            ctx.section_facts = extract_for_composition(ctx, spec)
        return ctx

    @staticmethod
    def _patient_record_files(
        structural_dir: str, own_file: str, cache: _PatientRecordCache | None = None
    ) -> list[dict[str, Any]]:
        """The patient's other structural records (own file excluded).

        Files are named ``ENC-<patient_id>-<first encounter>.json``. The
        patient id is read off ``own_file`` and only names of exactly that
        shape match, so ``ENC-POP-000053-BABY-...`` (the files of an id that
        extends this one) are not this patient's. A record whose
        own ``patient.patient_id`` differs is skipped as well. Issue #3446.

        With a ``cache`` (one per pass) the patient's files are parsed once
        and the returned dicts are shared: do not mutate them. Issue #4755.
        """
        stem = own_file[: -len(".json")] if own_file.endswith(".json") else own_file
        head = stem.rsplit("-", 1)[0]
        patient_id = head[len("ENC-") :] if head.startswith("ENC-") else head
        if cache is None:
            cache = _PatientRecordCache(max_patients=1)
        records: list[dict[str, Any]] = []
        for name, other in cache.records(structural_dir, head):
            if name == own_file:
                continue
            recorded = (other.get("patient") or {}).get("patient_id")
            if recorded and recorded != patient_id:
                continue
            records.append(other)
        return records

    def _patient_prior_labs(
        self, structural_dir: str, own_file: str, cache: _PatientRecordCache | None = None
    ) -> list[Any]:
        """The lab results (country reporting unit) of the patient's other
        structural records. Issues #3273, #3446."""
        labs: list[Any] = []
        for other in self._patient_record_files(structural_dir, own_file, cache):
            labs.extend(other.get("lab_results") or [])
        return list(reported_lab_results(labs, self.country))

    @staticmethod
    def _patient_other_encounters(
        structural_dir: str,
        own_file: str,
        own_record: dict[str, Any] | None = None,
        cache: _PatientRecordCache | None = None,
    ) -> list[dict[str, Any]]:
        """The encounters of the patient's other structural records, and the
        ones appended to ``own_record`` besides its first (the immunization
        enricher's vaccination visits live in the record of the visit they
        were attached to; the note's own encounter is excluded by its id where
        the list is read). Issues #3407, #3446, #3465."""
        from clinosim.modules.document.narrative._interval_events import other_encounters

        records = NarrativePass._patient_record_files(structural_dir, own_file, cache)
        if own_record is not None:
            records.append(own_record)
        return other_encounters(records)

    @staticmethod
    def _parse_rehab_sessions(raw: list[Any]) -> list[Any]:
        """Coerce ``RehabSession.session_datetime`` back to ``datetime`` after the
        structural-CIF JSON round trip.

        ``write_cif`` serializes ``RehabSession`` dataclasses (whose
        ``session_datetime`` field is a ``datetime``) to JSON, turning the value
        into an ISO string — same lossy round trip that ``parse_iso_datetime``
        already handles for ``admission_datetime``/``discharge_datetime``.
        The rehabilitation_plan section builders
        (``build_rp_session_frequency`` / ``build_rp_functional_status`` /
        ``build_rp_basic_movement``) call ``.date()`` / compare via
        ``min``/``max`` on this field — a raw string round-trips fine through
        dict access but breaks those calls (first surfaced by the full-chain
        integration test that exercised the real structural-CIF JSON path
        rather than an in-memory fixture).
        """
        parsed_sessions = []
        for session in raw:
            session_datetime = _o(session, "session_datetime", None)
            parsed_date = parse_iso_datetime(session_datetime)
            if parsed_date is not None and isinstance(session, dict):
                session = {**session, "session_datetime": parsed_date}
            parsed_sessions.append(session)
        return parsed_sessions

    @staticmethod
    def _resolve_disease_protocol(condition_event: Any) -> Any | None:
        """Resolve the DiseaseProtocol for a known_disease condition event.

        Only ``condition_type == "known_disease"`` carries a disease id in
        ``ground_truth_diseases[0]`` (ED stores an encounter condition id;
        outpatient follow-ups store ICD codes). ``load_disease_protocol`` is
        lru_cached (PR #133) so the per-patient call is cheap; the returned
        protocol is a SHARED instance and must not be mutated.
        """
        if str(_o(condition_event, "condition_type", "") or "") != "known_disease":
            return None
        gt = _o(condition_event, "ground_truth_diseases", []) or []
        if not gt:
            return None
        disease_id = str(gt[0])
        from clinosim.modules.disease.protocol import load_disease_protocol

        try:
            return load_disease_protocol(disease_id)
        except FileNotFoundError:
            logger.warning(
                "narrative context: unknown disease id %r in condition_event — disease_protocol falls back to None",
                disease_id,
            )
            return None

    @staticmethod
    def _principal_disease_id(condition_event: Any) -> str:
        """``ground_truth_diseases[0]`` of a ``mixed`` condition event (an
        admission for several diseases has no single protocol; Issue #3245),
        else ``""``. The caller checks that it names a disease."""
        if str(_o(condition_event, "condition_type", "") or "") != "mixed":
            return ""
        gt = _o(condition_event, "ground_truth_diseases", []) or []
        return str(gt[0]) if gt else ""

    @staticmethod
    def _co_disease_ids(condition_event: Any) -> list[str]:
        """``ground_truth_diseases[1:]`` of a ``mixed`` condition event (Issue
        #3392), else ``[]``."""
        if str(_o(condition_event, "condition_type", "") or "") != "mixed":
            return []
        return [str(d) for d in (_o(condition_event, "ground_truth_diseases", []) or [])[1:] if d]

    @staticmethod
    def _resolve_encounter_protocol(condition_event: Any) -> Any | None:
        """Resolve the encounter condition protocol for an ed_visit event.

        ``simulate_ed_visit`` stores the encounter condition id in
        ``ground_truth_diseases[0]`` with ``condition_type="ed_visit"`` (both
        EMERGENCY and outpatient-typed encounter-YAML visits go through it).
        Outpatient chronic/post-discharge follow-ups store ICD codes instead —
        not recoverable; encounter_protocol stays None there.
        """
        if str(_o(condition_event, "condition_type", "") or "") != "ed_visit":
            return None
        gt = _o(condition_event, "ground_truth_diseases", []) or []
        if not gt:
            return None
        condition_id = str(gt[0])
        from clinosim.modules.encounter.protocol import load_encounter_condition

        try:
            return load_encounter_condition(condition_id)
        except FileNotFoundError:
            logger.warning(
                "narrative context: unknown encounter condition id %r in "
                "condition_event — encounter_protocol falls back to None",
                condition_id,
            )
            return None

    @staticmethod
    def _collect_medications(patient_dict: dict[str, Any]) -> list[Any]:
        """MAR entries only as ``ctx.medications`` (in-hospital administrations).

        adv-1 I-1: ``discharge_prescription.items`` were previously merged in
        here, which leaked ICU drips (Dobutamine / Norepinephrine) and
        protocol-prefixed in-hospital orders into the discharge_medications
        narrative section. In-hospital consumers
        (``extract_medication_facts`` / ``section_extractor``) read the MAR
        shape ``drug_name`` (+ optional ``dose``); discharge prescriptions are
        collected separately by ``_collect_discharge_medications``.
        """
        return list(patient_dict.get("medication_administrations", []) or [])

    @staticmethod
    def _collect_discharge_medications(patient_dict: dict[str, Any]) -> list[Any]:
        """``discharge_prescription.items`` normalized to the consumer shape.

        Only source for ``ctx.discharge_medications`` (adv-1 I-1). Inpatient
        rx items carry ``drug_name`` (``simulator/inpatient.py``
        ``_build_discharge_prescription``) while outpatient renewal items
        carry ``drug`` (``simulator/outpatient.py``); both shapes are
        normalized to ``{"drug_name", "dose"}`` here (spec §2b decision:
        adapt the source to the consumer contract, not vice versa).
        """
        rx = patient_dict.get("discharge_prescription") or None
        if rx is None:
            return []
        items: list[Any] = []
        for item in _o(rx, "items", []) or []:
            drug = str(_o(item, "drug_name", "") or _o(item, "drug", "") or "")
            if drug:
                entry: dict[str, Any] = {"drug_name": drug, "dose": str(_o(item, "dose", "") or "")}
                # Issue #3389: the route, read with the schedule by
                # ``_prescription_line.prescription_bits``.
                if _o(item, "route", None):
                    entry["route"] = str(_o(item, "route", ""))
                # Issue #3896: the decision on a home anticoagulant held in hospital.
                if _o(item, "reconciliation", None):
                    entry["reconciliation"] = str(_o(item, "reconciliation", ""))
                # Issue #3244: the schedule of the line (frequency and number of
                # days), read by the ED disposition's take-home prescription.
                schedule_days = _o(item, "duration_days", None) or _o(item, "days_supply", None)
                if _o(item, "frequency", None):
                    entry["rx_frequency"] = str(_o(item, "frequency", ""))
                # A chronic line's supply can be a word ("ongoing"), not a count.
                if isinstance(schedule_days, (int, float)) and schedule_days > 0:
                    entry["rx_duration_days"] = int(schedule_days)
                # Issue #2877: a statin titration, stated in the plan.
                # Issue #3107: a dose instruction authored for another
                # language (``dose_<lang>``; English is the base ``dose``
                # field, code-mapping spec §5.2, so ``dose_en`` is not used).
                if isinstance(item, dict):
                    for key, value in item.items():
                        if re.fullmatch(r"dose_[a-z]{2}", str(key)) and key != "dose_en" and value:
                            entry[key] = str(value)
                # Issue #4293: the protocol entry's instruction (the INR target
                # of warfarin), the English base field and its other languages.
                if isinstance(item, dict):
                    for key in ("instruction", "instruction_ja"):
                        if item.get(key):
                            entry[key] = str(item[key])
                for key in ("titrated_from_dose", "titration_ldl", "titration_panel_on"):
                    if _o(item, key, None) is not None:
                        entry[key] = _o(item, key, None)
                items.append(entry)
        return items

    @staticmethod
    def _compute_los_days(patient_dict: dict[str, Any], encounter_dict: dict[str, Any]) -> int:
        """LOS in whole days from admission→discharge dates.

        In-progress encounters (AD-32 snapshot truncation) reuse the document
        engine's physiological_states proxy — single edit point, no duplicated
        proxy rule (``clinosim.modules.document.engine.compute_los_days``).
        """
        from clinosim.modules.document.engine import (
            compute_los_days as _engine_los,
        )

        admission_dt = parse_iso_datetime(encounter_dict.get("admission_datetime"))
        if admission_dt is None:
            return 1
        discharge_dt = parse_iso_datetime(encounter_dict.get("discharge_datetime"))
        states = patient_dict.get("physiological_states", []) or []
        return _engine_los(admission_dt, discharge_dt, list(states))

    @staticmethod
    def _stub_day_index(stub: dict[str, Any], encounter_dict: dict[str, Any]) -> int:
        """0-based hospital day of one document stub (spec §2b per-stub day).

        Derived from the stub's ``period_start`` (fallback:
        ``authored_datetime``) minus the encounter admission date. Missing /
        unparseable dates → 0 (pre-1a behavior); negative deltas are clamped
        to 0 (defensive — stubs never precede admission in production).
        """
        stub_dt = parse_iso_datetime(stub.get("period_start")) or parse_iso_datetime(stub.get("authored_datetime"))
        admission_dt = parse_iso_datetime(encounter_dict.get("admission_datetime"))
        if stub_dt is None or admission_dt is None:
            return 0
        return max(0, (stub_dt.date() - admission_dt.date()).days)

    @staticmethod
    def _previous_authored_times(stubs: list[dict[str, Any]]) -> list[datetime | None]:
        """For each stub, the latest earlier authored time among the stubs of the
        same encounter (``None`` for the first or an untimed stub): the end of the
        period the previous note covered (Issue #3677)."""
        times = [parse_iso_datetime(s.get("authored_datetime"), lenient=True) for s in stubs]
        out: list[datetime | None] = []
        for stub, when in zip(stubs, times, strict=True):
            earlier = [
                t
                for other, t in zip(stubs, times, strict=True)
                if t is not None
                and when is not None
                and t < when
                and other.get("encounter_id") == stub.get("encounter_id")
            ]
            out.append(max(earlier) if earlier else None)
        return out

    def _find_matching_stubs(self, patient_dict: dict[str, Any], spec: DocumentTypeSpec) -> list[dict[str, Any]]:
        """Return ALL stubs matching ``spec.type_key``, in document-list order.

        A single encounter can carry multiple stubs with the same
        ``task_type`` (e.g. ``progress_note`` × ``los_days`` for a
        multi-day inpatient stay — see ``document_enricher``'s ``daily``
        branch in ``engine.py``). Returning only the first match silently
        drops every subsequent day's narrative (PR-90 class silent-no-op).
        """
        docs: list[dict[str, Any]] = patient_dict.get("documents", []) or []
        return [doc for doc in docs if doc.get("task_type") == spec.type_key]

    def _document_timestamp(self, stub: dict[str, Any], encounter_dict: dict[str, Any]) -> str:
        """Deterministic per-document ``generated_at``: the document's own time (Issue #3276).

        The stub's ``authored_datetime``, else its ``period_end``, else the
        encounter's ``discharge_datetime``. A naive CIF time gets the
        country profile's ``timezone`` suffix, the representation FHIR
        ``DocumentReference.date`` uses for the same value; an explicit
        offset is kept. No document time → ``""`` (never invented).

        The byte-diff / regression contract (``test_template_pass_deterministic``)
        requires identical output for identical inputs, so the wall clock is
        not used here (AD-16); it is reserved for run metadata such as the
        version manifest's ``generated_at``.
        """
        for raw in (
            stub.get("authored_datetime"),
            stub.get("period_end"),
            encounter_dict.get("discharge_datetime") if isinstance(encounter_dict, dict) else None,
        ):
            dt = parse_iso_datetime(raw)
            if dt is None:
                continue
            if dt.tzinfo is not None:
                return dt.isoformat().replace("+00:00", "Z")
            return dt.isoformat() + country_profile(self.country).timezone
        return ""

    def _output_to_wrapper(
        self, output: NarrativeOutput, generator: str, generated_at: str
    ) -> ClinicalDocumentNarrative:
        return ClinicalDocumentNarrative(
            text=output.raw_text,
            sections=output.sections,
            structured=output.structured,
            generator=generator,
            generator_metadata=output.metadata,
            generated_at=generated_at,
            facts_used=output.facts_used,
        )

    def _write(
        self,
        narrative_dir: str,
        encounter_id: str,
        stub: dict[str, Any],
        wrapper: ClinicalDocumentNarrative,
        spec: DocumentTypeSpec,
    ) -> None:
        enc_dir = os.path.join(narrative_dir, encounter_id)
        # Perf (2026-10-17): cache the per-encounter dir creation so we
        # don't pay a `os.makedirs(..., exist_ok=True)` syscall per
        # stub. Profile at p=2000 5-year showed 64,768 mkdir calls =
        # 7s of pure syscall overhead for the same ~N encounters
        # worth of dirs (each encounter has many stubs on multi-day
        # inpatient stays).
        if enc_dir not in self._created_narrative_dirs:
            os.makedirs(enc_dir, exist_ok=True)
            self._created_narrative_dirs.add(enc_dir)
        filename = self._filename_for(stub, spec)
        _narr = asdict(wrapper)
        # Issue #1157: drop the ``structured`` field from the on-disk
        # JSON when it is empty. The field is reserved for the
        # QUESTIONNAIRE_RESPONSE emit path (per its docstring) but no
        # current doc type populates it, so every existing narrative
        # doc carried an empty ``{}`` that consumers had to skip past.
        # Retain when populated (once QUESTIONNAIRE_RESPONSE lands
        # or any future doc type opts in).
        if not _narr.get("structured"):
            _narr.pop("structured", None)
        payload = {
            "document_id": stub["document_id"],
            "encounter_id": encounter_id,
            "narrative": _narr,
        }
        with open(os.path.join(enc_dir, filename), "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)

    def _filename_for(self, stub: dict[str, Any], spec: DocumentTypeSpec) -> str:
        """Filename keyed by ``document_id`` (unique per stub).

        Keying by ``task_type`` alone silently overwrites every stub past the
        first when an encounter carries N stubs of the same task_type (e.g.
        ``progress_note`` on a multi-day inpatient stay). ``document_id`` is
        unique per stub (e.g. ``doc-ENC-1-progress_note-day-1``) and is
        already filesystem-safe (letters/digits/hyphens/underscores only).
        """
        return f"{stub.get('document_id', 'unknown')}.json"


class TemplateNarrativePass(NarrativePass):
    """Stage 2 default: template-based narrative pass (no LLM dependency)."""

    def __init__(
        self,
        cif_dir: str,
        version_id: str = "template",
        *,
        country: str,
        tasks: list[str] | None = None,
        rng_seed: int = 42,
        generator: NarrativeGenerator | None = None,
        patient_filter: str | None = None,
        concurrency: int = 1,
        patients: Collection[str] | None = None,
        records: Collection[str] | None = None,
        extracts: Mapping[str, dict[str, Any]] | None = None,
    ):
        # F-5 adv-1: `self._rng` was allocated here from rng_seed but never
        # consumed — TemplateNarrativeGenerator is deterministic given the
        # structural CIF (fact ordering only; no RNG draws).
        # Removed to eliminate the aspirational-scaffold no-op wiring
        # (LLMNarrativePass will re-allocate if it needs one).
        super().__init__(
            cif_dir,
            version_id,
            country,
            tasks,
            rng_seed,
            generator=generator if generator is not None else TemplateNarrativeGenerator(),
            patient_filter=patient_filter,
            concurrency=concurrency,
            patients=patients,
            records=records,
            extracts=extracts,
        )

    def _generator_name(self) -> str:
        return "template"

    def _prefers_patient_first_walk(self) -> bool:
        """Template pass is deterministic string composition with zero
        LLM calls, so the AD-65 Bedrock cross-request prompt-cache
        contract does not apply. Switch to patient-first walk order
        for the 10× perf win (patient JSON loaded once per run
        instead of ``len(specs) × len(languages)`` times).
        """
        return True


class LLMNarrativePass(NarrativePass):
    """Stage 2 LLM-backed narrative pass.

    Wraps ``LLMNarrativeGenerator`` (template base + per-section LLM
    replacement per ``DocumentTypeSpec.stage2_strategy``) around the base
    walk order — (doc_type, language) group serial is inherited unchanged,
    which keeps Bedrock prompt cache hit rates maximal (AD-65).

    All LLM traffic goes through the injected ``LLMService`` (AD-11):
    retry, disk PromptCache and token accounting live in the service; the
    in-memory ``NarrativeCache`` (layer 1, clinical-context key) is owned
    per pass instance for cross-patient reuse within one run. The manifest
    ``llm_cost_report`` is wired from ``LLMService.cost_report()``.
    """

    def __init__(
        self,
        cif_dir: str,
        llm: LLMService,
        version_id: str = "llm",
        *,
        country: str,
        tasks: list[str] | None = None,
        rng_seed: int = 42,
        patient_filter: str | None = None,
        concurrency: int = 1,
    ):
        from clinosim.modules.document.narrative.cache import NarrativeCache
        from clinosim.modules.document.narrative.llm_generator import LLMNarrativeGenerator

        self.llm = llm
        self._llm_generator = LLMNarrativeGenerator(
            template_generator=TemplateNarrativeGenerator(),
            llm=llm,
            cache=NarrativeCache(),
        )
        super().__init__(
            cif_dir,
            version_id,
            country,
            tasks,
            rng_seed,
            generator=self._llm_generator,
            patient_filter=patient_filter,
            concurrency=concurrency,
        )

    def run(self) -> NarrativeVersionManifest:
        """Base walk + loud all-fallback detection (I-2).

        A dead provider (e.g. Ollama server down) must not pass silently:
        when at least one processed doc was template_seed-eligible and ZERO
        docs got LLM content, every call failed — print a stderr WARNING.
        Not an exception: ``narrate`` must remain usable offline (the
        template fallback output itself is valid).
        """
        import sys

        manifest = super().run()
        gen = self._llm_generator
        if gen.eligible_docs > 0 and gen.llm_docs == 0:
            print(
                f"WARNING: narrate produced 0 LLM documents out of "
                f"{gen.eligible_docs} template_seed-eligible docs — every LLM "
                f"call fell back to template output. Check provider "
                f"connectivity/config. Sampled reasons: {gen.fallback_reasons}",
                file=sys.stderr,
            )
        return manifest

    def _generator_name(self) -> str:
        return f"{LLM_GENERATOR_PREFIX}{self.llm.provider_name_narrative or 'none'}"

    def _generator_config(self) -> dict[str, Any]:
        return {
            "provider": self.llm.provider_name_narrative,
            "mode": self.llm.mode,
            "narrative_model_map": dict(self.llm.narrative_model_map),
        }

    def _llm_cost_report(self) -> dict[str, Any]:
        """Service-level cost report + generator-level fallback counters (I-2).

        The service counters (total_calls / fallback_count) only see calls
        that REACHED the service; the generator counters expose docs whose
        LLM path never fired or fell back to template.
        """
        report = dict(self.llm.cost_report())
        gen = self._llm_generator
        report["generator_llm_docs"] = gen.llm_docs
        report["generator_fallback_docs"] = gen.fallback_docs
        report["generator_fallback_reasons"] = list(gen.fallback_reasons)
        return report
