"""Decides the administration route of an order (oral, intravenous and so on): route words in the
order win, else the catalog default route of the drug, else oral. It is shared by the order engine,
the medication administration record and the Japanese drug order code, and draws no random number.
It sets the route in generated orders.

Medication administration route of an order (Issue #2295, #2389, #3999).

``determine_route`` is the order-side heuristic the order engine, the MAR and
the JP drug-order-code plug-in share: route words in the order win, else the
drug's catalog ``default_route`` applies, else PO. RNG-free.
"""

from __future__ import annotations

import re

from clinosim.codes.drugs import drug_ref, get_drug
from clinosim.fired_counters import count

_IV_TOKENS = frozenset({"IV", "DRIP", "INTRAVENOUS", "INFUSION"})
_SC_TOKENS = frozenset({"SC", "SUBCUTANEOUS"})
_IM_TOKENS = frozenset({"IM", "INTRAMUSCULAR"})


def determine_route(drug_name: str, clinical_intent: str, drug_id: str = "") -> str:
    """Determine medication administration route (order-side heuristic).

    Route words in the order win (whole words only, Issue #2295: the former
    substring tests routed oral drugs by letters inside their names). Without
    one, the drug's catalog ``default_route`` applies (Issue #2389), else PO.
    """
    tokens = set(re.findall(r"[A-Z0-9]+", f"{drug_name} {clinical_intent}".upper()))
    drug = get_drug(drug_id or drug_ref(drug_name))
    default = drug.default_route if drug is not None else ""
    if tokens & _IV_TOKENS:
        route = "IV"
    elif tokens & _SC_TOKENS or default == "SC":
        route = "SC"
    elif tokens & _IM_TOKENS:
        route = "IM"
    else:
        route = default or "PO"
    count("order.route.determined")
    count(f"order.route.{route}")
    return route
