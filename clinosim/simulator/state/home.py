"""The dataset home: where a run saves its state and outputs, with the state replaced atomically.

Layout of a home ``HOME``::

    HOME/state/            the current saved state
    HOME/state.new/        the state of the run in progress (renamed to state/ once every output is written)
    HOME/state.prev/       the state the last replacement kept
    HOME/deltas/<end>/     the outputs of the run that ended on ``<end>``
    HOME/deltas/latest     a symbolic link to the newest delta
    HOME/lock              locked while a run or a load works on the home
    HOME/loaded.json       what each FHIR server has acknowledged (``state/loaded.py``)
"""

from __future__ import annotations

import contextlib
import os
import shutil
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from clinosim.simulator.state.checkpoint import CHECKPOINT_FILE, StateError
from clinosim.simulator.state.ledger import LEDGER_FILE
from clinosim.simulator.state.store import CORE_FILE, PATIENT_STORE, QUEUE_FILE

STATE_FILES = (CHECKPOINT_FILE, CORE_FILE, QUEUE_FILE, PATIENT_STORE, LEDGER_FILE)


@dataclass(frozen=True)
class DatasetHome:
    """A dataset home directory and the paths inside it."""

    root: Path

    @property
    def state_dir(self) -> Path:
        """The current saved state."""
        return self.root / "state"

    @property
    def new_state_dir(self) -> Path:
        """Where the running command writes its state before it replaces ``state_dir``."""
        return self.root / "state.new"

    @property
    def prev_state_dir(self) -> Path:
        """The state the last replacement set aside."""
        return self.root / "state.prev"

    def delta_dir(self, end: date) -> Path:
        """The output directory of the run that ends on ``end``."""
        return self.root / "deltas" / end.isoformat()


def _clear_state_dir(directory: Path) -> None:
    """Delete the known state files of ``directory`` and the directory; refuse when it holds anything else."""
    if not directory.exists():
        return
    unknown = sorted(p.name for p in directory.iterdir() if p.name not in STATE_FILES)
    if unknown:
        raise StateError(f"{directory} holds a file that is not part of a saved state: {unknown[0]}")
    for name in STATE_FILES:
        path = directory / name
        if path.exists():
            path.unlink()
    directory.rmdir()


def prepare_fresh(home: DatasetHome) -> None:
    """Get ``home`` ready for a first save: refuse when it already holds a state, clear a leftover ``state.new``."""
    if home.state_dir.exists():
        raise StateError(f"{home.state_dir}: HOME already holds a saved state; choose another HOME")
    _clear_state_dir(home.new_state_dir)


def commit_state(home: DatasetHome) -> None:
    """Make ``state.new`` the state: the old ``state`` becomes ``state.prev`` (the older ``state.prev`` is deleted)."""
    _clear_state_dir(home.prev_state_dir)
    if home.state_dir.exists():
        home.state_dir.rename(home.prev_state_dir)
    home.new_state_dir.rename(home.state_dir)


def prepare_resume(home: DatasetHome) -> None:
    """Refuse a ``home`` that cannot be resumed: no state, or a ``state.prev`` with a foreign file. Changes nothing.

    A ``state.prev`` holding a file that is not part of a saved state is refused now, so that
    :func:`commit_state` cannot fail after the outputs are written.
    """
    if not home.state_dir.is_dir():
        raise StateError(f"{home.root}: HOME holds no saved state")
    if home.prev_state_dir.exists():
        unknown = sorted(p.name for p in home.prev_state_dir.iterdir() if p.name not in STATE_FILES)
        if unknown:
            raise StateError(f"{home.prev_state_dir} holds a file that is not part of a saved state: {unknown[0]}")


def clear_leftover_new_state(home: DatasetHome) -> None:
    """Delete the ``state.new`` a failed run left; call it right before the run writes its own."""
    _clear_state_dir(home.new_state_dir)


WORK_PREFIX = "work-"


def clear_leftover_work(home: DatasetHome) -> None:
    """Delete the ``work-*`` directories a killed resume left directly under HOME (directories only)."""
    for path in sorted(home.root.iterdir()):
        if path.name.startswith(WORK_PREFIX) and path.is_dir() and not path.is_symlink():
            shutil.rmtree(path, ignore_errors=True)


LOCK_FILE = "lock"
LATEST = "latest"


def _try_lock(fd: int) -> None:
    """Take an exclusive lock on ``fd`` without waiting; ``OSError`` when another process holds it."""
    if sys.platform == "win32":
        import msvcrt

        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextlib.contextmanager
def lock_home(home: DatasetHome) -> Iterator[None]:
    """Hold the lock of ``home`` (created when it does not exist) while the block runs.

    The lock is one of the operating system on ``HOME/lock``, so it ends with its process, also a killed one; the file
    itself stays and means nothing. Raises ``StateError`` when another process holds it.
    """
    home.root.mkdir(parents=True, exist_ok=True)
    fd = os.open(home.root / LOCK_FILE, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        try:
            _try_lock(fd)
        except OSError:
            raise StateError(
                f"{home.root}: another clinosim simulate or load is running on this HOME; try again when it has ended"
            ) from None
        yield
    finally:
        os.close(fd)  # closing releases the lock


def point_latest(home: DatasetHome, output: Path) -> None:
    """Make ``HOME/deltas/latest`` a symbolic link to ``output``; what is there and is not a link stays."""
    latest = home.root / "deltas" / LATEST
    if latest.exists() and not latest.is_symlink():
        print(f"clinosim: warning: {latest} is not a symbolic link and was left as it is", file=sys.stderr)
        return
    latest.parent.mkdir(parents=True, exist_ok=True)
    pending = latest.with_name(f"{LATEST}.new")
    try:
        pending.unlink(missing_ok=True)
        pending.symlink_to(os.path.relpath(output.resolve(), latest.parent.resolve()), target_is_directory=True)
        os.replace(pending, latest)
    except OSError as exc:  # for example Windows without the right to create links
        print(f"clinosim: warning: {latest} could not be updated: {exc.strerror}", file=sys.stderr)
