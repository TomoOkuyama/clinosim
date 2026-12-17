"""The country rule that decides where LOINC stays out of a country's FHIR output.

LOINC is the international laboratory and document vocabulary; a country whose practice codes these elements in another
system (Japan: JLAC10 for laboratory tests, the JP Core document codes for documents) lists them in
``locale/<cc>/code_mapping_loinc.yaml`` (kind ``country-mapping``). This module loads and validates that file; the FHIR
walker that applies it is ``modules/output/fhir_r4/post_process/loinc_policy.py``. A country with no such file keeps
every LOINC coding.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from clinosim.datafiles import load_validated_yaml
from clinosim.locale._io import _country_dir

__all__ = ["ACTIONS", "LoincPolicy", "LoincRule", "TargetCode", "load_loinc_policy"]

ACTIONS = ("drop_if_coded", "drop", "replace", "map", "map_or_keep")


class _TargetModel(BaseModel):
    """A code of a code system of clinosim's registry (``system`` is a registry key)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    system: str = Field(min_length=1)
    code: str = Field(min_length=1)


class _RuleModel(BaseModel):
    """One rule of the file: where it applies and what it does."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    resource: str = Field(min_length=1)
    element: str = Field(min_length=1)
    action: str
    category: list[str] = Field(default_factory=list)
    to: _TargetModel | None = None
    table: str | None = None

    @field_validator("action")
    @classmethod
    def _known_action(cls, value: str) -> str:
        if value not in ACTIONS:
            raise ValueError(f"action is one of {ACTIONS}, got {value!r}")
        return value

    @model_validator(mode="after")
    def _replace_has_target(self) -> _RuleModel:
        if (self.action == "replace") != (self.to is not None):
            raise ValueError("`to` is given when, and only when, the action is `replace`")
        if (self.action in ("map", "map_or_keep")) != (self.table is not None):
            raise ValueError("`table` is given when, and only when, the action is `map` or `map_or_keep`")
        return self


class _PolicyFile(BaseModel):
    """The whole rule file."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    rules: list[_RuleModel]
    tables: dict[str, dict[str, _TargetModel]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _tables_exist(self) -> _PolicyFile:
        missing = sorted({r.table for r in self.rules if r.table and r.table not in self.tables})
        if missing:
            raise ValueError(f"rules name tables that the file does not define: {missing}")
        return self


@dataclass(frozen=True)
class TargetCode:
    """A code that stands in for a LOINC code: a clinosim code-system key and the code."""

    system: str
    code: str


@dataclass(frozen=True)
class LoincRule:
    """One rule: the resource type, the resource's category codes it is limited to (empty = any), the element path,
    the action and, for ``replace``, the code that is added."""

    resource: str
    element: str
    action: str
    category: tuple[str, ...] = ()
    to: TargetCode | None = None
    table: str | None = None


@dataclass(frozen=True)
class LoincPolicy:
    """The loaded rule of one country."""

    rules: tuple[LoincRule, ...]
    tables: dict[str, dict[str, TargetCode]]

    def rules_for(self, resource_type: str) -> tuple[LoincRule, ...]:
        """The rules of a resource type, in file order (the first that fits an element wins)."""
        return tuple(r for r in self.rules if r.resource == resource_type)


@lru_cache(maxsize=8)
def load_loinc_policy(country: str) -> LoincPolicy | None:
    """The LOINC rule of ``country`` from ``locale/<cc>/code_mapping_loinc.yaml``, or ``None`` when the country has
    no such file (it keeps every LOINC coding)."""
    path = _country_dir(country) / "code_mapping_loinc.yaml"
    if not path.exists():
        return None
    data = _PolicyFile.model_validate(load_validated_yaml(path, _PolicyFile))
    rules = tuple(
        LoincRule(
            r.resource,
            r.element,
            r.action,
            tuple(r.category),
            TargetCode(r.to.system, r.to.code) if r.to else None,
            r.table,
        )
        for r in data.rules
    )
    tables = {name: {k: TargetCode(v.system, v.code) for k, v in table.items()} for name, table in data.tables.items()}
    return LoincPolicy(rules, tables)
