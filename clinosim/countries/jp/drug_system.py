"""Tells which Japanese drug code system (YJ, HOT7, HOT9 or HOT13) a drug code belongs to from the
shape of the code. It sets the code system URL on Japanese medication codes.

Country algorithms are registered by name and selected by the country profile (Issue #3144).
"""

from __future__ import annotations

from clinosim.codes.yj import jp_drug_system_key
from clinosim.country_profile import register_implementation


@register_implementation("drug_system", "jp_code_format")
def jp_drug_system(code: str, country: str) -> str:
    """The JP drug code family of ``code``."""
    return jp_drug_system_key(code)
