"""Gives the Japanese order code (the YJ drug code) of a drug entry of a disease YAML, chosen by the
drug and its route of administration. It is the same code the FHIR builders write on Japanese
medication orders.

The Japanese order code is derived from the drug catalog instead of an inline code in each disease
YAML (Issues #3194, #2351).

The drug catalog's YJ product for the drug and its route (the entry's
``route``, else the route in its dose string, else the name heuristic) — the
same code the FHIR builders emit; ``""`` when the catalog lists no product for
that route.
"""

from __future__ import annotations

from typing import Any

from clinosim.country_profile import register_implementation
from clinosim.fired_counters import count


@register_implementation("drug_order_code", "jp_route_product")
def jp_route_product(spec: dict[str, Any], country: str) -> str:
    """The YJ product code for the entry's drug and route."""
    from clinosim.codes.drugs import jp_drug_code_for_name, protocol_drug_name
    from clinosim.modules.order.engine import parse_dose_string
    from clinosim.modules.order.route import determine_route

    count("order_code.jp_route_product")
    drug = protocol_drug_name(spec)
    route = str(spec.get("route") or parse_dose_string(str(spec.get("dose") or "")).get("route") or "")
    count("order.route.jp_drug_code", when=not route)
    return jp_drug_code_for_name(drug, route or determine_route(drug, "")) or ""
