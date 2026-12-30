"""The form of an ICD-10 code in Japanese output.

clinosim holds ICD-10 codes in the WHO form (``I50.9``). The MHLW ICD-10 (2013) code system that Japanese output
codes with (``icd-10-mhlw``) lists them without the decimal point (``I509``), keeps the dagger or asterisk mark of a
few codes (``E112†``) and splits some injury codes by a fifth character, 0 closed and 1 open (``S7200`` / ``S7201``).
:func:`icd10_emit_code` is the one place that turns a code into the form its system lists; every builder of an ICD-10
coding passes the code through it and looks the display up with the WHO form. The table of the exceptions is
``locale/jp/code_mapping_icd10_form.yaml``. Other systems (ICD-10-CM, WHO ICD-10) keep their code unchanged.

Issue #4994.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import BaseModel, ConfigDict

from clinosim.datafiles import load_validated_yaml
from clinosim.locale._io import _country_dir

__all__ = ["icd10_emit_code", "mhlw_icd10_code"]

_FILE = "code_mapping_icd10_form.yaml"
_MHLW_KEY = "icd-10-mhlw"


class _InjuryModel(BaseModel):
    """The fifth characters of a closed and an open injury, and the codes that carry one."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    closed: str
    open: str
    codes: tuple[str, ...]


class _FileModel(BaseModel):
    """The file (its metadata header is read by the loader)."""

    model_config = ConfigDict(extra="forbid")

    suffixed: dict[str, str]
    injury_fifth_character: _InjuryModel


@lru_cache(maxsize=1)
def _load_table() -> _FileModel:
    path = _country_dir("JP") / _FILE
    return _FileModel.model_validate(load_validated_yaml(path, _FileModel))


def mhlw_icd10_code(code: str, *, open_wound: bool = False) -> str:
    """``code`` (WHO form) as the MHLW ICD-10 code system lists it: the dagger or asterisk form of a marked code, the
    closed fifth character of an injury code (the open one when ``open_wound``), else the code without its decimal
    point. An empty code stays empty."""
    if not code:
        return code
    table = _load_table()
    if code in table.suffixed:
        return table.suffixed[code]
    injury = table.injury_fifth_character
    if code in injury.codes:
        return code.replace(".", "") + (injury.open if open_wound else injury.closed)
    return code.replace(".", "")


def icd10_emit_code(system_key: str, code: str, *, open_wound: bool = False) -> str:
    """The code to write in a coding of ``system_key``: :func:`mhlw_icd10_code` for the MHLW ICD-10 system
    (``icd-10-mhlw``), ``code`` unchanged for every other system."""
    return mhlw_icd10_code(code, open_wound=open_wound) if system_key == _MHLW_KEY else code
