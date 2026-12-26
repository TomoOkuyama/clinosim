"""Save the engine state between the forward loop and the finishing steps, and restore it as a ``ForwardResult``.

The state is saved from a ``ForwardResult`` (what :func:`clinosim.simulator.engine.simulate_forward` returns) before
:func:`clinosim.simulator.engine.finish_run` rewrites the records. A restore rebuilds the objects the configuration
determines (protocols, demographics, healthcare, hospital operations, roster, follow-up data) from the saved
configuration, loads the rest from the state files, and returns a ``ForwardResult`` that ``finish_run`` accepts.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from pathlib import Path

import clinosim
from clinosim.countries import country_slot
from clinosim.locale.loader import load_chronic_followup
from clinosim.modules.newborn import restore_perinatal_baseline
from clinosim.simulator._dispatch import InpatientStayIndex
from clinosim.simulator.engine import ForwardResult, _ConfigSetup, _setup_from_config
from clinosim.simulator.phases._ed_slot import EDSlotSampler
from clinosim.simulator.phases._forward_loop import EventQueue, ForwardContext
from clinosim.simulator.state.checkpoint import (
    CHECKPOINT_SCHEMA,
    Checkpoint,
    StateError,
    check_build,
    check_classes,
    class_fingerprint,
    file_sha256,
    hospital_config_hash,
    read_checkpoint,
    source_commit,
    terminology_identity,
    verify_files,
    write_checkpoint,
)
from clinosim.simulator.state.ledger import (
    LEDGER_FILE,
    NO_LEDGER_MESSAGE,
    check_ledger_readable,
)
from clinosim.simulator.state.resume import check_terminology
from clinosim.simulator.state.store import capture_state, open_state, save_state, save_state_partial
from clinosim.types.config import SimulatorConfig


def save_engine_state(
    forward: ForwardResult,
    directory: Path,
    *,
    formats: Sequence[str],
    end_chain: Sequence[str] = (),
    previous: Path | None = None,
) -> Checkpoint:
    """Save the state the forward loop left, plus its checkpoint, into ``directory`` (new or empty).

    ``formats`` are the output formats the run writes and ``end_chain`` the end dates of earlier segments of the
    same line of runs (empty for a first run). With ``previous``, the state directory ``forward`` was restored from,
    only the units of the patients the forward loop touched (``forward.touched``) are written again; the others are
    copied. Returns the checkpoint that was written.
    """
    from clinosim.simulator._setup import _resolve_pop_size

    config = forward.config
    state = capture_state(forward.ctx)
    state.shared, state.source = forward.state_names, forward.state_source
    if previous is None or forward.touched is None:
        result = save_state(state, directory)
    else:
        state.loader = forward.units
        units = {r.patient.patient_id for r in state.patient_records}
        units.update(key[0] for key in state.patient_cache)
        units.update(key[0] for key in state.visit_day_spans)
        units.update(state.perinatal_emitted)
        # The units the forward loop asked for and the new ones: the only ones it can have changed. A unit that lost
        # all its entries is refused by the save.
        new = units - (set() if forward.units is None else set(forward.units.stored))
        asked = units if forward.units is None else forward.units.requested
        result = save_state_partial(state, previous, directory, (units & asked) | new)
    checkpoint = Checkpoint(
        schema=CHECKPOINT_SCHEMA,
        clinosim_version=clinosim.__version__,
        commit=source_commit(),
        config=config.model_dump(mode="json"),
        catchment_population=_resolve_pop_size(forward.hospital_ops, config),
        first_start=forward.window[0].isoformat(),
        end=forward.ctx.stop_day.isoformat(),
        end_chain=list(end_chain),
        hospital_config_hash=hospital_config_hash(forward.hospital_ops),
        formats=list(formats),
        terminology=terminology_identity(config.country),
        files=result.files,
        units_digest=result.units_digest,
        classes=result.classes,
        class_fingerprint=class_fingerprint(result.classes),
    )
    write_checkpoint(checkpoint, directory)
    return checkpoint


def _check_restorable(
    directory: Path, hospital_config_path: str | None, end: date | None, every_unit: bool
) -> tuple[Checkpoint, SimulatorConfig, _ConfigSetup]:
    """The refusals before any state file is loaded, in their one order; returns the checkpoint, the config and setup.

    The checkpoint must be from this version and commit, every file and every unit must match its
    recorded hash (checked before any class named in the checkpoint is imported), the class layout and the installed
    terminology must be the saved ones, and the hospital configuration must be the one saved. Raises
    :class:`StateError`.
    """
    checkpoint = read_checkpoint(directory)
    check_build(checkpoint)
    verify_files(checkpoint, directory, units=every_unit)
    check_classes(checkpoint)
    check_terminology(checkpoint)
    config = SimulatorConfig.model_validate(checkpoint.config)
    if end is not None:
        config = SimulatorConfig.model_validate(
            {
                **checkpoint.config,
                "time_range": [checkpoint.first_start, end.isoformat()],
                "snapshot_date": end.isoformat(),
            }
        )
    setup = _setup_from_config(config, hospital_config_path)
    current = hospital_config_hash(setup.hospital_ops)
    if current != checkpoint.hospital_config_hash:
        raise StateError(
            f"hospital_config_hash: saved {checkpoint.hospital_config_hash}, current {current}; "
            "pass the --hospital-config the first run used (the state records only its hash)"
        )
    return checkpoint, config, setup


def check_restorable(
    directory: Path, *, hospital_config_path: str | None = None, every_unit: bool = True
) -> Checkpoint:
    """Run every refusal of :func:`restore_forward_result` without loading any state file; returns the checkpoint.

    Lets a caller stop on a state it cannot restore before it writes anything. A state without a ledger is refused
    too: a resume needs it to write the delta. The ledger is only opened to check its tables, not loaded.
    """
    checkpoint = _check_restorable(directory, hospital_config_path, None, every_unit)[0]
    if LEDGER_FILE not in checkpoint.files:
        raise StateError(NO_LEDGER_MESSAGE)
    check_ledger_readable(directory)
    return checkpoint


def add_ledger_to_state(state_dir: Path) -> None:
    """Record the hash of the ledger the run wrote into the state directory in ``checkpoint.json``.

    The checkpoint's file list then covers the ledger, so ``verify_files`` checks it like every other state file.
    """
    checkpoint = read_checkpoint(state_dir)
    checkpoint.files[LEDGER_FILE] = file_sha256(state_dir / LEDGER_FILE)
    write_checkpoint(checkpoint, state_dir)


def restore_forward_result(
    directory: Path, *, hospital_config_path: str | None = None, end: date | None = None, on_demand: bool = False
) -> ForwardResult:
    """Load a saved state as a ``ForwardResult`` that :func:`finish_run` can finish.

    With ``end`` the configuration becomes the saved one with ``time_range=(first start, end)`` and
    ``snapshot_date=end``; the window end, stop day and vital-status date follow from it. Everything else stays as
    saved.

    With ``on_demand`` the patients' units stay in the store: ``ForwardResult.units`` reads them when the forward loop
    or the caller asks, and a damaged unit is refused then.

    Refuses (:class:`StateError`) as :func:`check_restorable` does, before reading any state file as objects.
    """
    _, config, setup = _check_restorable(directory, hospital_config_path, end, not on_demand)

    restore_perinatal_baseline({})
    state = open_state(directory)
    units = state.loader
    assert units is not None
    if not on_demand:
        units.load_all()
    ctx = ForwardContext(
        config=config,
        master_seed=config.random_seed,
        population=state.population,
        patient_records=state.patient_records,
        patient_cache=state.patient_cache,
        prev_admission_cache={},
        hospital_state=state.hospital_state,
        hospital_ops=setup.hospital_ops,
        beds_total=setup.hospital_ops.get("resource_capacity", {}).get("inpatient_beds", 200),
        inpatient_departments=setup.inpatient_departments,
        protocols=setup.protocols,
        healthcare=setup.healthcare,
        roster=setup.roster,
        demo=setup.demo,
        followup_data=load_chronic_followup(),
        country_key=country_slot(config.country, scheme="legacy_japan"),
        window=setup.window,
        stop_day=setup.stop_day,
        dispatch_state=state.dispatch_state,
        visit_day_spans=state.visit_day_spans,
        inpatient_stays=InpatientStayIndex(),
        known_persons=state.known_persons,
        n_life_events=state.n_life_events,
        n_hospital_events=state.n_hospital_events,
    )
    ctx.load_patient = units.request
    ctx.queue = EventQueue.restore(state.queue_heap, state.queue_next_seq)
    ctx.ed_sampler = EDSlotSampler(ctx)
    ctx.ed_sampler.restore_state(state.ed_sampler_state)
    return ForwardResult(
        config=config,
        ctx=ctx,
        window=setup.window,
        vital_as_of=setup.vital_as_of,
        hospital_scale=setup.hospital_scale,
        hospital_ops=setup.hospital_ops,
        roster=setup.roster,
        state_names=state.shared,
        state_source=state.source,
        units=units,
    )
