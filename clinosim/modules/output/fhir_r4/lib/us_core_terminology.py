"""The extra codings US output adds to meet a US Core 9.0.0 value set.

Some elements are coded for every country with a code that US Core's value set
does not list (an operating room has no v3-RoleCode code; the HL7
practitioner-role code of a doctor is not in the Care Team Member Function
value set). ``clinosim/codes/data/us-core-terminology.yaml`` names the code US
Core accepts; :func:`us_core_coding` returns it for a country whose profile
applies US Core and nothing for any other country, so Japanese output keeps the
single coding it always had. It affects ``Location.type`` and
``PractitionerRole.code`` in US output only.
"""

from __future__ import annotations

from functools import cache
from typing import Any

from clinosim.codes import data_table
from clinosim.country_profile import country_profile
from clinosim.modules.output.fhir_r4.lib.common import system_coding


@cache
def _table(section: str) -> dict[str, dict[str, str]]:
    raw = data_table("us-core-terminology").get(section) or {}
    return {str(key): {str(k): str(v) for k, v in entry.items()} for key, entry in raw.items()}


def us_core_coding(section: str, key: str, country: str, lang: str) -> dict[str, Any] | None:
    """The Coding ``key`` has in ``section`` of the US Core terminology table, or
    ``None`` when the country does not apply US Core or the table has no entry.

    Args:
        section: ``location_type`` or ``practitioner_role_function``.
        key: the entry key (a location kind, an HL7 practitioner-role code).
        country: country code; only one whose profile uses ``us_core`` gets a coding.
        lang: output language of the display (English for an English-only system).
    """
    if not country_profile(country).uses("us_core"):
        return None
    entry = _table(section).get(key)
    if not entry:
        return None
    return system_coding(entry["system"], entry["code"], lang)
