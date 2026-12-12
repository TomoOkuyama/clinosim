"""Identity module: assigns resident identifiers and insurance numbering to generated people through a
provider chosen per country. get_provider resolves a country's numbering rules and
assign_identities runs the numbering pass after the population is generated. It sets identifiers
and insurance numbers.

Identifiers and insurance numbering are a country-pluggable module (AD-54).

Country-pluggable: `get_provider(country)` resolves the numbering rules;
`assign_identities(...)` runs the post-population numbering pass.
"""

from clinosim.modules.identity.assign import assign_identities
from clinosim.modules.identity.registry import get_provider

__all__ = ["get_provider", "assign_identities"]
