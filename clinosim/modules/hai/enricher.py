"""Hospital-acquired infection enricher: samples infection onsets from the CDC NHSN per-line-day risk
rates for each device record, stores the infection events in the record and appends a microbiology
result so the FHIR builder writes the culture. It uses its own random sub-stream so the main stream
is untouched. It adds infections and cultures to the generated output.

HAI enricher.

Consumes extensions["device"] written by the device enricher. Samples HAI onsets via CDC NHSN
per-line-day risk rates, writes list[HAIEvent] under extensions["hai"],
appends a MicrobiologyResult to record.microbiology so the existing
fhir_r4/labs/microbiology.py builder emits the culture automatically.
Independent per-patient sub-seed (ENRICHER_SEED_OFFSETS["hai"] = 0x4841
"HA") keeps the main RNG untouched (AD-16).
"""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np

from clinosim import determinism
from clinosim.fired_counters import count
from clinosim.modules._shared import get_attr_or_key as _get
from clinosim.modules._shared import get_or_create_container, normalize_probabilities
from clinosim.modules.antibiotic import ANTIBIOTIC_LOINC_LOOKUP
from clinosim.modules.hai import HAI_EVENT_ID_PREFIX, HAI_TYPES
from clinosim.modules.hai.engine import (
    _add_days,
    _sample_organism,
    hai_culture_order_id,
    load_hai_codes,
    load_hai_organisms,
    load_hai_rates,
    load_hai_specimens,
    sample_hai_onset,
)
from clinosim.seeding import ENRICHER_SEED_OFFSETS, derive_sub_seed
from clinosim.types.hai import HAIEvent
from clinosim.types.microbiology import MicrobiologyResult, SusceptibilityResult

_SIR = ("S", "I", "R")

_DEVICE_TO_HAI = {
    "cvc": "clabsi",
    "indwelling_catheter": "cauti",
    "mechanical_ventilator": "vap",
}

_REQUIRED_FORCE_HAI_KEYS = ("hai_type", "onset_offset_days", "organism_snomed")


def _get_forced_hai_event(ctx) -> dict | None:
    """Return the first ForcedScenario.force_hai_event if set + valid, else None.

    deterministic HAI testing infrastructure. A non-None
    return overrides stochastic per-line-day risk sampling — for each
    device of the matching hai_type, exactly one HAI event is emitted
    at placement_date + onset_offset_days using the supplied organism.

    validate ``hai_type`` against the
    canonical ``HAI_TYPES`` tuple AT CONSUME TIME so case-mismatch /
    typo (e.g. ``"CAUTI"`` uppercase, ``"cauti "`` trailing space)
    raises ``ValueError`` loudly instead of silently no-op'ing every
    device. Also validates required keys are present.
    """
    forced_scenarios = getattr(ctx.config, "forced_scenarios", None) or []
    for fs in forced_scenarios:
        fe = getattr(fs, "force_hai_event", None)
        if not isinstance(fe, dict):
            continue
        if not fe.get("hai_type"):
            continue
        missing = [k for k in _REQUIRED_FORCE_HAI_KEYS if k not in fe]
        if missing:
            raise ValueError(
                f"ForcedScenario.force_hai_event missing required keys "
                f"{missing}; required={list(_REQUIRED_FORCE_HAI_KEYS)}, "
                f"got={sorted(fe.keys())}"
            )
        if fe["hai_type"] not in HAI_TYPES:
            raise ValueError(
                f"ForcedScenario.force_hai_event hai_type "
                f"{fe['hai_type']!r} not in canonical HAI_TYPES "
                f"{HAI_TYPES} (case-sensitive)"
            )
        return fe
    return None


def enrich_hai(ctx) -> None:
    """post_records enricher entry point.

    Walks ctx.records, samples HAI per device, writes
    extensions["hai"] + appends culture MicrobiologyResults.

    if any ForcedScenario.force_hai_event is set, bypass
    Poisson per-line-day sampling for matching devices (deterministic
    test infrastructure).
    """
    # Local import to break the hai/__init__ → enricher → hai circular chain.
    from clinosim.modules.hai import load_hai_antibiogram  # noqa: PLC0415

    rates_cfg = load_hai_rates()["hai_rates"]
    codes_cfg = load_hai_codes()["hai_codes"]
    organisms_cfg = load_hai_organisms()["hai_organisms"]
    specimens_cfg = load_hai_specimens()["hai_specimens"]
    antibiogram_cfg = load_hai_antibiogram()
    forced = _get_forced_hai_event(ctx)
    for rec in ctx.records:
        patient = _get(rec, "patient")
        pid = _get(patient, "patient_id", "") if patient else ""
        rng = determinism.default_rng(
            derive_sub_seed(
                ctx.master_seed,
                ENRICHER_SEED_OFFSETS["hai"],
                pid or "x",
            )
        )
        ext = _get(rec, "extensions", {}) or {}
        devices = ext.get("device", []) or []
        if not devices:
            continue
        hai_events: list[HAIEvent] = []
        for device in devices:
            # NHSN rates are ICU device-day rates; a catheter placed outside
            # an ICU stay carries no sampled infection (Issue #3516).
            if _get(device, "origin", "icu_stay") != "icu_stay":
                continue
            device_type = _get(device, "device_type", "")
            hai_type = _DEVICE_TO_HAI.get(device_type)
            if not hai_type:
                continue
            if forced is not None:
                # RNG isolation (AD-16):
                # mirror the non-forced firing path's EXACT rng-method
                # sequence so downstream consumers see an identical
                # stream offset. The non-forced firing path executes:
                #   sample_hai_onset:  rng.random() [always]
                #                      rng.integers(2, line_days) [when fires]
                #   _sample_organism:  rng.choice(snomeds, p=weights)
                # When line_days < 2 the non-forced path returns BEFORE
                # any draws (no firing possible), so the forced path
                # must also short-circuit (a forced HAI on a < 2-day
                # device line is clinically impossible anyway).
                from datetime import date as _d

                placement = _d.fromisoformat(_get(device, "placement_date", ""))
                removal_raw = _get(device, "removal_date", None)
                line_days = (
                    (_d.fromisoformat(removal_raw) - placement).days
                    if removal_raw
                    else 7  # snapshot in-progress fallback
                )
                if line_days < 2:
                    continue
                # Mirror sample_hai_onset's exact draws (firing branch)
                _ = rng.random()
                if line_days <= 2:
                    # sample_hai_onset returns after the firing draw here
                    # (no eligible onset day), so no further draws.
                    continue
                _ = rng.integers(2, line_days)
                # Mirror _sample_organism's exact draw via choice with
                # the matching weight distribution for this hai_type
                _organism_weights = [o.get("weight", 0.0) for o in organisms_cfg.get(hai_type, [])]
                if _organism_weights and sum(_organism_weights) > 0:
                    _probs = normalize_probabilities(_organism_weights, fallback="raise")
                    _ = rng.choice(len(_organism_weights), p=_probs)
                if hai_type != forced["hai_type"]:
                    continue
                onset_offset: int | None = int(forced["onset_offset_days"])
                organism = forced["organism_snomed"]
            else:
                occurred, onset_offset = sample_hai_onset(device, rates_cfg[hai_type], rng)
                if not occurred or onset_offset is None:
                    continue
                organism = _sample_organism(organisms_cfg[hai_type], rng)
            enc_id = _get(device, "encounter_id", "")
            placement_date = _get(device, "placement_date", "")
            hai_id = f"{HAI_EVENT_ID_PREFIX}{enc_id}-{hai_type}-{len(hai_events)}"
            assert onset_offset is not None  # gated above (either forced branch or `continue` on None)
            onset_date = _add_days(placement_date, onset_offset)
            ev = HAIEvent(
                hai_id=hai_id,
                encounter_id=enc_id,
                hai_type=hai_type,
                source_device_id=_get(device, "device_id", ""),
                icd10_code=codes_cfg[hai_type]["icd10_us_billable"],
                snomed_code=codes_cfg[hai_type]["snomed"],
                onset_date=onset_date,
                organism_snomed=organism,
                culture_specimen_id=f"spec-hai-{hai_id}",
            )
            count(f"hai.event.{hai_type}")
            hai_events.append(ev)
            append_hai_culture(rec, ev, specimens_cfg[hai_type], onset_date, antibiogram_cfg, rng)
        if hai_events:
            get_or_create_container(rec, "extensions", dict)["hai"] = hai_events
            drop_hai_cultures_after_death(rec)


def drop_hai_cultures_after_death(rec) -> None:
    """Issue #4448: no HAI culture is reported after the patient died.

    The culture is reported two days after the onset, so an infection that
    starts less than two days before an in-hospital death would be reported
    after it. The terminal-course rule (``drop_reports_after_death``) removes
    such a culture and cancels its order (``hai_culture_order_id``). The
    infection itself, its onset before the death, stays. Runs after the
    record's draws; draws nothing. Counts ``hai.culture.after_death.dropped``."""
    from clinosim.modules.clinical_course.terminal_course import drop_reports_after_death, record_death_time

    death = record_death_time(rec)
    if death is None:
        return
    drop_reports_after_death(
        _get(rec, "orders", None) or [],
        get_or_create_container(rec, "microbiology", list),
        death,
        reported_at=lambda m: m.reported_datetime if m.hai_event_id else None,
        order_id=lambda m: hai_culture_order_id(m.encounter_id, m.hai_event_id),
        counter="hai.culture.after_death.dropped",
    )


def append_hai_culture(
    rec,
    hai: HAIEvent,
    spec_cfg: dict,
    onset_date: str,
    antibiogram_cfg: dict,
    rng: np.random.Generator,
) -> None:
    """Append a MicrobiologyResult so fhir_r4/labs/microbiology.py emits the culture.

    Populates susceptibilities via NHSN-anchored antibiogram lookup keyed by
    (hai_type, organism_snomed). Sets hai_event_id as a backref for the antibiotic narrowing pass.
    """
    onset_dt = datetime.fromisoformat(onset_date)
    micro = MicrobiologyResult(
        encounter_id=hai.encounter_id,
        specimen=spec_cfg["specimen"],
        specimen_snomed=spec_cfg["specimen_snomed"],
        test_loinc=spec_cfg["test_loinc"],
        collected_datetime=onset_dt,
        reported_datetime=onset_dt + timedelta(days=2),
        growth=True,
        organism_snomed=hai.organism_snomed,
        quantitation="positive",
        susceptibilities=[],
        hai_event_id=hai.hai_id,
    )
    organism_table = antibiogram_cfg.get(hai.hai_type, {}).get(hai.organism_snomed, {})
    for abx_key, sir_probs in organism_table.items():
        loinc = ANTIBIOTIC_LOINC_LOOKUP.get(abx_key)
        if not loinc:
            continue  # unreachable at runtime
        probs_arr = np.asarray(sir_probs, dtype=float)
        if probs_arr.sum() <= 0:
            continue
        probs = normalize_probabilities(sir_probs, fallback="raise")
        interp = _SIR[int(rng.choice(len(_SIR), p=probs))]
        micro.susceptibilities.append(SusceptibilityResult(antibiotic_loinc=str(loinc), interpretation=interp))
    get_or_create_container(rec, "microbiology", list).append(micro)
    # Issue #2640: the culture drawn for the suspected HAI is a culture order.
    from clinosim.locale.i18n import t
    from clinosim.locale.loader import order_test_display
    from clinosim.modules.observation.microbiology import workup_culture_order
    from clinosim.types.encounter import Order, OrderStatus, OrderType

    name = workup_culture_order(str(spec_cfg["specimen"]))
    if name:
        encounters = _get(rec, "encounters", []) or []
        attending = next(
            (
                _get(e, "attending_physician_id", "")
                for e in encounters
                if _get(e, "encounter_id", "") == hai.encounter_id
            ),
            "",
        )
        get_or_create_container(rec, "orders", list).append(
            Order(
                order_id=hai_culture_order_id(hai.encounter_id, hai.hai_id),
                encounter_id=hai.encounter_id,
                patient_id=str(_get(_get(rec, "patient", None), "patient_id", "") or ""),
                order_type=OrderType.LAB,
                display_name=name,
                urgency="stat",
                clinical_intent=t("encounter_intent.hai_culture", "en", test=name),
                clinical_intent_ja=t("encounter_intent.hai_culture", "ja", test=order_test_display(name, "ja")),
                ordered_datetime=onset_dt,
                ordered_by=str(attending or ""),
                status=OrderStatus.PLACED,
            )
        )
