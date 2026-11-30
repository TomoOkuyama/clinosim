"""The home medications a disease protocol holds at discharge (Issue #4243).

A protocol's ``medication_holds`` entry with ``applies_at_discharge`` holds its
drugs on the discharge prescription (Issues #3441, #4221), the patient's home
medications included. :func:`discharge_hold_drug_keys` is that rule, by drug
identity; :func:`held_home_medications` names the home medications it kept off
a discharge prescription. The simulator's write-back of the stay records them
as held medications and the discharge documents name them, from this one
function. Draws nothing.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from clinosim.codes.drugs import drug_key
from clinosim.modules._shared import get_attr_or_key as _o


def discharge_hold_drug_keys(protocol: Any) -> frozenset[str]:
    """The drug keys of ``protocol``'s ``medication_holds`` entries that apply
    at discharge (``applies_at_discharge``; the default is admission only)."""
    keys: set[str] = set()
    for hold in _o(protocol, "medication_holds", None) or []:
        if not hold.get("applies_at_discharge", False):
            continue
        for drug in hold.get("drugs", []) or []:
            if key := drug_key(str(drug)):
                keys.add(key)
    return frozenset(keys)


def held_home_medications(protocol: Any, home_medications: Iterable[Any], prescribed: Iterable[str]) -> list[Any]:
    """The home medications (``HomeMedication`` or dict) that ``protocol``
    holds at discharge and that are not among the ``prescribed`` drug names,
    each drug once, in home-list order."""
    held_keys = discharge_hold_drug_keys(protocol) if protocol is not None else frozenset()
    if not held_keys:
        return []
    on_rx = {drug_key(str(name)) for name in prescribed}
    out: list[Any] = []
    seen: set[str] = set()
    for med in home_medications or []:
        key = drug_key(str(_o(med, "drug_name", "") or ""))
        if key and key in held_keys and key not in on_rx and key not in seen:
            seen.add(key)
            out.append(med)
    return out
