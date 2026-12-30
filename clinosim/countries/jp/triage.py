"""Japan Triage and Acuity Scale (JTAS): records the emergency triage level under the Japanese scale.
The level itself is drawn from the same severity distribution as the US Emergency Severity Index.
It affects the triage level of Japanese emergency visits.

Country algorithms are registered by name and selected by the country profile (Issue #3144).

The level is drawn from the severity distribution shared with ESI
(:func:`clinosim.modules.triage.engine.sample_triage_level`); the scale names
the level system the level is recorded under.
"""

from __future__ import annotations

from clinosim.country_profile import register_implementation


@register_implementation("triage_scale", "jtas")
def jtas_scale() -> str:
    """Japan Triage and Acuity Scale."""
    return "JTAS"
