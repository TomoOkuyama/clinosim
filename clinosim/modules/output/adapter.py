"""Registry of output-format adapters: an adapter reads a CIF directory and writes one export format, so a new format
registers one adapter here instead of changing the command-line dispatch.

The CIF is the only simulation output; adapters depend only on the CIF, `clinosim.codes` and `clinosim.locale`.

CIF is the only simulation output (AD-17). Format adapters read the CIF directory and
emit a concrete export format. New formats (SS-MIX, FHIR R3, ...) register one adapter
here instead of editing CLI dispatch. Adapters depend only on CIF + clinosim.codes +
clinosim.locale (AD-17 / AD-25).
"""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

if TYPE_CHECKING:
    from clinosim.modules.output.fhir_r4.export_facts import ExportFacts


@dataclass(frozen=True)
class PartialExport:
    """The part of a CIF an export writes when the rest of its output stands from an earlier run (a resume).

    ``records`` are the keys of the records to write. ``facts`` is what their output takes from every record of
    their patients. ``held_elsewhere(type, id, record key)`` tells whether a resource that the record builds belongs
    to an earlier record that is not in ``records``, whose copy stands. Of the records ``refreshed`` only the
    resources that a date alone can change are written (``next_change.REFRESHED_TYPES``). ``changed(resource)``,
    when given, is asked about each resource about to be written: the export leaves the unchanged ones out of its
    files and writes no used-codes catalog, because its output is then a delta, which has its own.
    ``written(resource)``, when given, is told each resource the export writes.
    """

    records: Collection[str]
    facts: ExportFacts
    held_elsewhere: Callable[[str, str, str], bool]
    refreshed: Collection[str] = ()
    changed: Callable[[dict[str, Any]], bool] | None = None
    written: Callable[[dict[str, Any]], None] | None = None


@dataclass
class OutputContext:
    """Shared, format-agnostic context passed to every adapter.

    Public API (``clinosim.api.OutputContext``). An adapter may read all fields:
    ``country`` (pass it through to the converter), ``narrative_version`` (the narrative
    layer to merge, ``"current"`` by default), ``options`` (format-specific extras;
    unknown keys are to be ignored), ``patients`` (export these patients only; ``None``:
    everyone), ``part`` (export only some records, :class:`PartialExport`; ``None``: all) and
    ``on_resource`` (an adapter that writes resources with ids calls it with ``(type, id, patient
    id, record key)`` for each, the patient id being ``""`` for a resource of no patient and the
    record key the CIF record it is written at (``""`` for a shared one), and again for each later
    record that builds the same resource).
    New fields are added with defaults only.
    """

    country: str = "US"
    # Narrative layer to merge in via CIFReader — "current"
    # resolves cif/narratives/current_version.txt (falling back to "template"
    # when absent); an explicit version_id may also be passed. The CLI wires
    # this from the CLI (`export-fhir --narrative-version`).
    narrative_version: str = "current"
    # format-specific extras (forward-compatible)
    options: dict[str, object] = field(default_factory=dict)
    patients: Collection[str] | None = None
    on_resource: Callable[[str, str, str, str], None] | None = None
    part: PartialExport | None = None


@runtime_checkable
class OutputAdapter(Protocol):
    """A CIF-consuming export adapter. Implementations are plain classes (duck-typed).

    Public API (``clinosim.api.OutputAdapter``): register an instance with
    ``register_output_adapter``. ``convert`` reads the CIF directory and writes the
    format under ``out_dir``.
    """

    format_id: str  # registry key + CLI value, e.g. "fhir-r4"
    description: str  # shown in CLI help / available_formats()
    subdir: str  # output subdirectory name, e.g. "fhir_r4"

    def convert(self, cif_dir: str, out_dir: str, ctx: OutputContext) -> None: ...


_ADAPTERS: dict[str, OutputAdapter] = {}
_builtins_loaded = False


def register_output_adapter(adapter: OutputAdapter) -> None:
    """Register (or replace) an adapter by its format_id. Idempotent.

    The built-in adapters are loaded first, so a registration made before the
    first ``get_adapter`` call is not overwritten when they load.
    """
    _ensure_builtins()
    _ADAPTERS[adapter.format_id] = adapter


def _ensure_builtins() -> None:
    """Import the built-in adapters module once so it self-registers."""
    global _builtins_loaded
    if not _builtins_loaded:
        _builtins_loaded = True
        import clinosim.modules.output.adapters_builtin  # noqa: F401  (registers on import)


def get_adapter(format_id: str) -> OutputAdapter:
    """Return the adapter for format_id, or raise KeyError with the available list."""
    _ensure_builtins()
    if format_id not in _ADAPTERS:
        raise KeyError(f"Unknown output format {format_id!r}. Available: {', '.join(sorted(_ADAPTERS))}")
    return _ADAPTERS[format_id]


def available_formats() -> list[tuple[str, str]]:
    """Return [(format_id, description), ...] sorted by format_id."""
    _ensure_builtins()
    return sorted((a.format_id, a.description) for a in _ADAPTERS.values())
