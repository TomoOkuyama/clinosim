"""The 9-digit receipt code of a Japanese procedure.

A Japanese procedure is recorded with its fee-schedule section number (``J038``). Japanese claims and the JP Core
Procedure profile carry the 9-digit receipt code of the medical practice master instead. This module reads
``locale/<cc>/code_mapping_procedure_receipt.yaml`` and answers, for a section number, the procedure type and the
recorded length, which receipt code the procedure has, or ``""`` when the table has no row for it. The name of the
code is not held here: it is read from the fetched JP Core code system (``jp-procedure-medical``).

Issue #4982.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import BaseModel, ConfigDict, Field

from clinosim.datafiles import load_validated_yaml
from clinosim.locale._io import _country_dir

__all__ = ["jp_receipt_code", "receipt_code_rows"]

_FILE = "code_mapping_procedure_receipt.yaml"


class _RowModel(BaseModel):
    """One row of a section: the code and the conditions under which it applies."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str = Field(pattern=r"^\d{9}$")
    type: str = ""
    min_minutes: int | None = None
    max_minutes: int | None = None


class _FileModel(BaseModel):
    """The file (its metadata header is read by the loader): the rows by section number."""

    model_config = ConfigDict(extra="forbid")

    sections: dict[str, list[_RowModel]]


@lru_cache(maxsize=8)
def receipt_code_rows(country: str) -> dict[str, tuple[_RowModel, ...]]:
    """The rows of ``country``'s receipt-code table by section number (empty when the country has no table)."""
    path = _country_dir(country) / _FILE
    if not path.exists():
        return {}
    data = _FileModel.model_validate(load_validated_yaml(path, _FileModel))
    return {section: tuple(rows) for section, rows in data.sections.items()}


def jp_receipt_code(country: str, section: str, procedure_type: str = "", minutes: float | None = None) -> str:
    """The 9-digit receipt code of the procedure recorded as ``section`` (with ``procedure_type`` and its length in
    ``minutes``) in ``country``'s table, or ``""`` when the table has no row that fits."""
    wanted = str(procedure_type or "").casefold()
    for row in receipt_code_rows(country).get(str(section or ""), ()):
        if row.type and row.type.casefold() != wanted:
            continue
        if row.min_minutes is not None and (minutes is None or minutes < row.min_minutes):
            continue
        if row.max_minutes is not None and (minutes is None or minutes > row.max_minutes):
            continue
        return row.code
    return ""
