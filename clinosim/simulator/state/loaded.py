"""The loaded ledger: which delta of a dataset home each FHIR server has acknowledged.

A run computes its delta against the last state it wrote, whether or not anything loads it. ``HOME/loaded.json`` holds,
per server, the end date of the newest delta whose resources that server has all accepted. Before a later delta is
loaded, every delta between that date and it is loaded in order, so a failed load is caught up and nothing is skipped.
The cost is that of the pending deltas; the history before them is not read.

A run says which home its output belongs to in ``<output>/dataset.json``: the home relative to the output directory,
``base_end`` and ``end``. It is beside ``fhir_r4/``, whose files stay those of a run without a home.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import httpx

from clinosim.simulator.state.checkpoint import StateError
from clinosim.simulator.state.home import DatasetHome

__all__ = [
    "DATASET_FILE",
    "LOADED_FILE",
    "DeltaRef",
    "already_loaded",
    "loaded_end",
    "pending_outputs",
    "read_ref",
    "record_loaded",
    "stamp_output",
]

DATASET_FILE = "dataset.json"
LOADED_FILE = "loaded.json"


@dataclass(frozen=True)
class DeltaRef:
    """An output directory of a dataset home, as its ``dataset.json`` describes it."""

    output: Path
    home: DatasetHome
    base_end: str | None  # None: the full output of the first run
    end: str


def _write_json(path: Path, value: dict[str, Any]) -> None:
    """Replace ``path`` in one step, so a killed process leaves the old or the new content."""
    temporary = path.with_name(f"{path.name}.new")
    with open(temporary, "w", encoding="utf-8") as fh:
        json.dump(value, fh, indent=2, ensure_ascii=False)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(temporary, path)


def stamp_output(output: Path, home: DatasetHome, *, base_end: str | None, end: str) -> None:
    """Name the home in ``<output>/dataset.json``."""
    relative = os.path.relpath(home.root.resolve(), Path(output).resolve())
    _write_json(Path(output) / DATASET_FILE, {"home": Path(relative).as_posix(), "base_end": base_end, "end": end})


def _day(value: object) -> str:
    """``value`` when it is a date as ``YYYY-MM-DD`` (the name of a delta directory), else ``ValueError``."""
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError(value)
    return value


def _output_dir(target: Path) -> Path:
    """The output directory of the path given to ``load`` (the directory, or its ``fhir_r4/``), links resolved."""
    output = Path(target).resolve()
    return output.parent if output.name == "fhir_r4" else output


def read_ref(target: Path) -> DeltaRef | None:
    """The ``dataset.json`` of the output ``target``, or None when it names no home that holds a state."""
    output = _output_dir(target)
    try:
        entry = json.loads((output / DATASET_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(entry, dict):
        return None
    try:
        base_end = None if entry["base_end"] is None else _day(entry["base_end"])
        end = _day(entry["end"])
        home = DatasetHome((output / str(entry["home"])).resolve())
    except (KeyError, TypeError, ValueError):
        return None
    if not home.state_dir.is_dir() or (base_end is not None and base_end >= end):
        return None
    return DeltaRef(output=output, home=home, base_end=base_end, end=end)


def _server_key(server: str) -> str:
    """The server URL as the ledger names it: without user name, password and trailing slash."""
    return str(httpx.URL(server).copy_with(username=None, password=None)).rstrip("/")


def _servers(home: DatasetHome) -> dict[str, str]:
    path = home.root / LOADED_FILE
    if not path.exists():
        return {}
    try:
        servers = json.loads(path.read_text(encoding="utf-8"))["servers"]
        return {str(k): _day(v) for k, v in servers.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise StateError(f"{path} cannot be read; it records what each server has loaded") from None


def loaded_end(home: DatasetHome, server: str) -> str | None:
    """The end date of the newest delta ``server`` has acknowledged, or None."""
    return _servers(home).get(_server_key(server))


def record_loaded(home: DatasetHome, server: str, end: str) -> None:
    """Record that ``server`` has every resource up to the delta ending on ``end``."""
    servers = _servers(home)
    servers[_server_key(server)] = end
    _write_json(home.root / LOADED_FILE, {"servers": servers})


def pending_outputs(ref: DeltaRef, server: str) -> list[DeltaRef]:
    """The deltas to load for ``server`` to reach ``ref``, oldest first and ending with ``ref``.

    Raises ``StateError`` for a delta older than the loaded one, and when a delta between them is not in HOME.
    """
    loaded = loaded_end(ref.home, server)
    if loaded is not None and ref.end < loaded:
        raise StateError(
            f"{ref.output} ends on {ref.end}, older than the delta already loaded into this server ({loaded}); "
            "loading it would move the server back in time"
        )
    chain = [ref]
    while (base := chain[0].base_end) is not None and (loaded is None or base > loaded):
        earlier = read_ref(ref.home.delta_dir(date.fromisoformat(base)))
        if (
            earlier is None
            or earlier.end != base
            or earlier.home != ref.home
            or not (earlier.output / "fhir_r4").is_dir()
        ):
            raise StateError(
                f"the base of {chain[0].output} is the delta ending on {base}, which the server does not have and "
                f"{ref.home.delta_dir(date.fromisoformat(base))} does not hold; load that delta first"
            )
        chain.insert(0, earlier)
    return chain


def already_loaded(target: Path, server: str) -> str | None:
    """The end date of ``target`` when it is a delta of a home that was loaded and then deleted, else None."""
    ref = read_ref(target)
    if ref is None or (ref.output / "fhir_r4").exists():
        return None
    loaded = loaded_end(ref.home, server)
    return ref.end if loaded is not None and ref.end <= loaded else None
