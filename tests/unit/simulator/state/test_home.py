"""Tests of the dataset home: the fresh-save refusal, the leftover clean-up and the state rotation."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from clinosim.simulator.state.checkpoint import StateError
from clinosim.simulator.state.home import (
    STATE_FILES,
    DatasetHome,
    clear_leftover_new_state,
    commit_state,
    prepare_fresh,
    prepare_resume,
)


def _fill(directory: Path, text: str) -> None:
    """Create ``directory`` with the four state files, each holding ``text``."""
    directory.mkdir(parents=True)
    for name in STATE_FILES:
        (directory / name).write_text(text)


def test_paths(tmp_path: Path) -> None:
    """The paths follow the layout."""
    home = DatasetHome(tmp_path)
    assert home.state_dir == tmp_path / "state"
    assert home.delta_dir(date(2025, 3, 31)) == tmp_path / "deltas" / "2025-03-31"


def test_fresh_save_refuses_existing_state(tmp_path: Path) -> None:
    """A home that holds a state is refused."""
    home = DatasetHome(tmp_path)
    _fill(home.state_dir, "x")
    with pytest.raises(StateError, match="already holds a saved state"):
        prepare_fresh(home)


def test_prepare_fresh_clears_leftover_new_state(tmp_path: Path) -> None:
    """A leftover ``state.new`` of a failed run is removed."""
    home = DatasetHome(tmp_path)
    _fill(home.new_state_dir, "x")
    prepare_fresh(home)
    assert not home.new_state_dir.exists()


def test_prepare_fresh_refuses_unknown_file(tmp_path: Path) -> None:
    """An unknown file in ``state.new`` is named and nothing is deleted."""
    home = DatasetHome(tmp_path)
    _fill(home.new_state_dir, "x")
    (home.new_state_dir / "mine.txt").write_text("keep")
    with pytest.raises(StateError, match="mine.txt"):
        prepare_fresh(home)
    assert all((home.new_state_dir / n).exists() for n in STATE_FILES)


def test_commit_state_rotates_prev(tmp_path: Path) -> None:
    """state goes to state.prev, state.new to state, and the old state.prev's files are deleted."""
    home = DatasetHome(tmp_path)
    _fill(home.prev_state_dir, "oldest")
    _fill(home.state_dir, "old")
    _fill(home.new_state_dir, "new")
    commit_state(home)
    assert not home.new_state_dir.exists()
    assert (home.state_dir / STATE_FILES[0]).read_text() == "new"
    assert (home.prev_state_dir / STATE_FILES[0]).read_text() == "old"


def test_commit_state_without_previous_state(tmp_path: Path) -> None:
    """A first commit has nothing to rotate."""
    home = DatasetHome(tmp_path)
    _fill(home.new_state_dir, "new")
    commit_state(home)
    assert (home.state_dir / STATE_FILES[0]).read_text() == "new"
    assert not home.prev_state_dir.exists()


def test_prepare_resume_needs_a_state(tmp_path: Path) -> None:
    """A home without a saved state is refused."""
    with pytest.raises(StateError, match="holds no saved state"):
        prepare_resume(DatasetHome(tmp_path))


def test_prepare_resume_changes_nothing(tmp_path: Path) -> None:
    """``prepare_resume`` only refuses: a leftover ``state.new`` stays."""
    home = DatasetHome(tmp_path)
    _fill(home.state_dir, "x")
    _fill(home.new_state_dir, "y")
    prepare_resume(home)
    assert home.new_state_dir.exists()
    assert home.state_dir.exists()


def test_clear_leftover_new_state(tmp_path: Path) -> None:
    """A leftover ``state.new`` of a failed run is removed; the state stays; no ``state.new`` is fine."""
    home = DatasetHome(tmp_path)
    _fill(home.state_dir, "x")
    clear_leftover_new_state(home)
    _fill(home.new_state_dir, "y")
    clear_leftover_new_state(home)
    assert not home.new_state_dir.exists()
    assert home.state_dir.exists()


def test_prepare_resume_refuses_stray_prev_file(tmp_path: Path) -> None:
    """A ``state.prev`` holding a foreign file is refused before anything is written."""
    home = DatasetHome(tmp_path)
    _fill(home.state_dir, "x")
    _fill(home.prev_state_dir, "p")
    (home.prev_state_dir / "notes.txt").write_text("keep")
    with pytest.raises(StateError, match="notes.txt"):
        prepare_resume(home)
