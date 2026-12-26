"""A saved state is refused, before anything is unpickled, when it is not the one this build wrote (Issue #5145)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from clinosim.simulator.engine import simulate_forward
from clinosim.simulator.state import checkpoint as checkpoint_module
from clinosim.simulator.state import engine_state as engine_state_module
from clinosim.simulator.state import resume as resume_module
from clinosim.simulator.state import store as store_module
from clinosim.simulator.state.checkpoint import CHECKPOINT_FILE, StateError
from clinosim.simulator.state.engine_state import restore_forward_result, save_engine_state
from clinosim.simulator.state.store import CORE_FILE, PATIENT_STORE, QUEUE_FILE
from clinosim.types.config import SimulatorConfig

HOSPITAL_CONFIG = Path(__file__).resolve().parents[3] / "clinosim" / "config" / "hospital_small.yaml"


@pytest.fixture(scope="module")
def saved(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A small saved state (p=50, one month, snapshot at the end), built once."""
    config = SimulatorConfig(
        catchment_population=50,
        time_range=("2025-01-01", "2025-01-31"),
        random_seed=42,
        country="US",
        snapshot_date="2025-01-31",
    )
    directory = tmp_path_factory.mktemp("refusals") / "state"
    save_engine_state(simulate_forward(config), directory, formats=["fhir-r4"])
    return directory


@pytest.fixture
def copy(saved: Path, tmp_path: Path) -> Path:
    """A fresh copy of the saved state that a test may damage."""
    target = tmp_path / "state"
    shutil.copytree(saved, target)
    return target


def _edit_checkpoint(directory: Path, **fields: object) -> None:
    """Rewrite ``checkpoint.json`` with ``fields`` replaced."""
    path = directory / CHECKPOINT_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    data.update(fields)
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.parametrize("name", [CORE_FILE, QUEUE_FILE, PATIENT_STORE])
def test_damaged_state_file_is_refused_before_loading(name: str, copy: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """One flipped byte of any state file is refused, naming the file, before the store starts loading.

    The store unpickles through its own ``_Unpickler``, so the loader entry points of the store (and the engine
    state module that imported ``load_state``) are patched to fail, as is ``_Unpickler.load`` itself.
    """
    path = copy / name
    raw = bytearray(path.read_bytes())
    raw[len(raw) // 2] ^= 0xFF
    path.write_bytes(bytes(raw))

    def fail(*args: object, **kwargs: object) -> None:
        pytest.fail("a state file was loaded before the checks passed")

    monkeypatch.setattr(store_module, "load_state", fail)
    monkeypatch.setattr(engine_state_module, "load_state", fail)
    monkeypatch.setattr(store_module, "_load_file", fail)
    monkeypatch.setattr(store_module, "_loads", fail)
    monkeypatch.setattr(store_module._Unpickler, "load", fail)
    with pytest.raises(StateError, match=name.replace(".", r"\.")):
        restore_forward_result(copy)


def test_terminology_change_refused_before_loading(copy: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A changed terminology identity is refused, naming the source, before the store starts loading.

    ``check_terminology`` lives in the resume module, which imports ``terminology_identity`` itself, so that name is
    patched there.
    """
    saved_identity = json.loads((copy / CHECKPOINT_FILE).read_text(encoding="utf-8"))["terminology"]
    changed = {**saved_identity, "snomed": "another-edition"}
    monkeypatch.setattr(resume_module, "terminology_identity", lambda country: changed)

    def fail(*args: object, **kwargs: object) -> None:
        pytest.fail("a state file was loaded before the terminology check")

    monkeypatch.setattr(engine_state_module, "load_state", fail)
    monkeypatch.setattr(store_module, "load_state", fail)
    monkeypatch.setattr(store_module._Unpickler, "load", fail)
    with pytest.raises(StateError, match="terminology snomed"):
        restore_forward_result(copy)


def test_version_mismatch_refused(copy: Path) -> None:
    """A state written by another clinosim version is refused."""
    _edit_checkpoint(copy, clinosim_version="0.0.1")
    with pytest.raises(StateError, match="clinosim_version"):
        restore_forward_result(copy)


def test_fingerprint_mismatch_refused(copy: Path) -> None:
    """A state whose class layout differs from the current one is refused."""
    _edit_checkpoint(copy, class_fingerprint="0" * 64)
    with pytest.raises(StateError, match="class_fingerprint"):
        restore_forward_result(copy)


def test_tampered_file_refused_before_any_class_is_imported(copy: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A damaged state file is refused on its hash before the checkpoint's class names are resolved."""
    path = copy / QUEUE_FILE
    path.write_bytes(path.read_bytes() + b"x")

    def fail(*args: object, **kwargs: object) -> None:
        pytest.fail("a class named in the checkpoint was resolved before the file hashes were checked")

    monkeypatch.setattr(checkpoint_module, "_resolve_class", fail)
    with pytest.raises(StateError, match=QUEUE_FILE.replace(".", r"\.")):
        restore_forward_result(copy)


def test_class_outside_clinosim_in_checkpoint_refused(copy: Path) -> None:
    """A checkpoint that names a class outside clinosim is refused (hashes are fine, so the class check runs)."""
    _edit_checkpoint(copy, classes=["os:PathLike"])
    with pytest.raises(StateError, match="outside clinosim"):
        restore_forward_result(copy)


def test_hospital_config_mismatch_refused(saved: Path) -> None:
    """Restoring with another hospital configuration file is refused."""
    with pytest.raises(
        StateError, match="hospital_config_hash: saved .*current .*--hospital-config the first run used"
    ):
        restore_forward_result(saved, hospital_config_path=str(HOSPITAL_CONFIG))


def test_checkpoint_fields_filled(saved: Path) -> None:
    """The checkpoint carries the end date, formats, the state files, the unit index digest and the classes."""
    from clinosim.simulator.state.checkpoint import read_checkpoint

    cp = read_checkpoint(saved)
    assert cp.end == "2025-01-31"
    assert cp.end_chain == []
    assert cp.formats == ["fhir-r4"]
    assert cp.first_start == "2025-01-01"
    assert cp.catchment_population > 0
    assert sorted(cp.files) == sorted([CORE_FILE, QUEUE_FILE])
    assert cp.units_digest  # the patient store has a hash per unit and this digest of their index
    assert cp.classes
