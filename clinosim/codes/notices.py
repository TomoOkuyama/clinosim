"""Reads the third-party notices of the bundled sources and writes them into a generated output directory.

The notices are written once, in ``clinosim/codes/third_party_notices.yaml``. The top-level ``NOTICE``
file carries the same text (a test compares them), and every generated output directory carries
``THIRD_PARTY_NOTICES.txt`` made from the entries of its country. It changes no generated patient data and
no other output file.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from clinosim.datafiles import load_data_yaml

__all__ = [
    "NOTICE_FILENAME",
    "entries_for_country",
    "load_notices",
    "render_block",
    "render_output_notice",
    "write_output_notice",
]

NOTICES_PATH = Path(__file__).resolve().parent / "third_party_notices.yaml"
NOTICE_FILENAME = "THIRD_PARTY_NOTICES.txt"

_PREAMBLE = """\
Third-party content in this output
==================================

The generated data in this directory (CIF, FHIR and other formats) was made by clinosim, which is
licensed under the MIT License. It contains codes, names and values that belong to other
organisations. This file lists, for the country of this output, the third-party sources that clinosim
bundles and the notice each owner's terms ask for. The list covers the sources this country's output
can contain, which can be more than the ones a given file uses.

This file states facts only: it does not grant, describe or interpret any licence on behalf of an
owner, and it is not legal advice. A user who uses or redistributes this data is responsible for
checking and holding any licence an owner requires. The same text is in the NOTICE file of the clinosim
repository, which also names sources that are fetched by the user and not bundled
(https://github.com/TomoOkuyama/clinosim).
"""


@lru_cache(maxsize=1)
def load_notices() -> dict[str, Any]:
    """The content of ``third_party_notices.yaml`` (``entries`` and ``covered_elsewhere``)."""
    return load_data_yaml(NOTICES_PATH)


def render_block(entry: dict[str, Any]) -> str:
    """One entry as it appears in ``NOTICE``: the heading, a dashed line of the same length, the text."""
    heading = str(entry["heading"])
    return f"{heading}\n{'-' * len(heading)}\n{str(entry['text']).rstrip()}\n"


def entries_for_country(country: str | None) -> list[dict[str, Any]]:
    """The entries whose data an output of ``country`` can contain (every entry with output countries
    when the country is unknown)."""
    code = (country or "").lower()
    out = []
    for entry in load_notices()["entries"]:
        countries = [c.lower() for c in entry.get("countries") or []]
        if not countries:
            continue
        if code in countries or code not in ("us", "jp"):
            out.append(entry)
    return out


def render_output_notice(country: str | None) -> str:
    """The text of ``THIRD_PARTY_NOTICES.txt`` for an output of ``country``."""
    blocks = [render_block(e) for e in entries_for_country(country)]
    text = _PREAMBLE + "\n\n" + "\n\n".join(blocks)
    if _writes_snomed(country):
        text += "\n\n" + _snomed_edition_statement()
    if statements := _rolling_edition_statements(country):
        text += "\n\n" + statements
    return text


def _writes_snomed(country: str | None) -> bool:
    """True when ``country``'s profile writes SNOMED CT codings (feature ``snomed_ct``)."""
    from clinosim.country_profile import country_profile

    try:
        return bool(country) and country_profile(str(country)).has_feature("snomed_ct")
    except (KeyError, ValueError):
        return False


def _snomed_edition_statement() -> str:
    """The SNOMED CT edition the display texts of this output were read from (clause 8.3.2 of the Affiliate License
    Agreement asks for the version when the user's own content is used; the Global Patient Set release otherwise)."""
    from clinosim.codes import snomed_gps

    return f"SNOMED CT edition of the display texts in this output: {snomed_gps.edition_label()}\n"


def _rolling_edition_statements(country: str | None) -> str:
    """The edition of each owner's rolling file (the procedure master) this country's output read its names from, with
    the SHA-256 of the file: the owner replaces the file at every update, so the edition is part of the record of the
    run. Empty when the country needs none or the file is not installed."""
    from clinosim.codes import fetched

    lines = []
    for source in fetched.required_sources(country) if country else []:
        record = fetched.rolling_record(source) if source.rolling is not None else None
        if record is not None:
            lines.append(
                f"{source.name}: names in this output were read from edition {record['edition']} "
                f"(SHA-256 {record['sha256']}; obtained from {record['origin']})"
            )
    return "\n".join(lines) + "\n" if lines else ""


def write_output_notice(output_root: str | Path, country: str | None) -> Path:
    """Write ``THIRD_PARTY_NOTICES.txt`` into the output directory ``output_root`` and return its path."""
    path = Path(output_root) / NOTICE_FILENAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_output_notice(country), encoding="utf-8")
    return path
