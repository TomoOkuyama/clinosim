"""Co-payment helpers of the resident identity: the age helpers and the category-rate co-payment rule
shared by the FHIR Coverage builder and the country plug-ins, reading the age gates and rates from
the identity locale configuration. It sets the co-payment on generated coverage data.

Copay helpers of the resident identity (Issue #3194, made public by Issue #4009).

The identity locale config (``identity.yaml``) holds the age gates and the
copay rates. This module is the public home of the age helpers and of the
category-rate copay rule that the FHIR Coverage builder and the country
plug-ins (``clinosim/countries/jp/copay.py``) share; they read the config
through ``clinosim.locale.loader.load_identity_config``.
"""

from __future__ import annotations

from datetime import date

from clinosim.age_bands import age_in_years
from clinosim.country_profile import register_implementation
from clinosim.fired_counters import count
from clinosim.locale.loader import load_identity_config


def age_on(dob: date, when: date) -> int:
    """Age in whole years on `when` (birthday-adjusted, standard convention)."""
    return age_in_years(dob, when)


def age_gate_config(country: str) -> dict[str, int]:
    """Return the age-gate thresholds from identity.yaml.

    JP defaults (Issue #923):
      - late_elderly_min_age: 75 (mandatory 後期高齢者医療制度 enrolment)
      - primary_subscriber_min_age: 18 (被保険者 slot legal minimum)
    """
    gates = load_identity_config(country).get("age_gates", {}) or {}
    return {
        "late_elderly_min_age": int(gates.get("late_elderly_min_age", 75)),
        "primary_subscriber_min_age": int(gates.get("primary_subscriber_min_age", 18)),
    }


@register_implementation("copay_rule", "category_rate")
def category_copay_pct(dob: date | None, on: date, patient_id: str, category: str, country: str) -> int:
    """Copay percentage (Coverage.costToBeneficiary) by insurance category,
    from identity.yaml ``copay.by_category`` / ``copay.default_pct`` (Issue
    #3194)."""
    count("copay.category_rate")
    cfg = load_identity_config(country).get("copay") or {}
    return int((cfg.get("by_category") or {}).get(category, cfg["default_pct"]))
