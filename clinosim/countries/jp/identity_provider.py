"""Japan identity provider: assigns health-insurance numbers and cards to people and households.

The identity module lets each country supply its own numbering rules (AD-54).

Numbering rules:
  - 社保 (employee): 記号 shared at the employer level (simplification: one
    記号 per household for the head's employer), member id shared, 枝番 per individual.
    Non-working dependents under 75 are 被扶養者 on the head's record.
  - 国保 (national): insurer + 記号 shared at the household level, 枝番 per individual.
  - 後期高齢者 (75+): per-individual enrollment, own member id, no household sharing.

Card / マイナ保険証 holding uses a Gaussian-copula household model: marginal
age-banded rates are preserved exactly while `household_icc` controls correlation.
"""

from __future__ import annotations

from statistics import NormalDist
from typing import Any

import numpy as np

import clinosim.modules.identity.generators as generators
from clinosim.age_bands import lookup_age_band
from clinosim.country_profile import register_implementation
from clinosim.fired_counters import count
from clinosim.locale.loader import resident_insurer_number
from clinosim.types import InsuranceEnrollment, NationalIdentity

_NORM = NormalDist()


def _rate_for_age(table: dict[str, float], age: int) -> float:
    """An age-banded rate, through the shared age-band helper (Issue #2738)."""
    return float(lookup_age_band(table, age, 0.0))


@register_implementation("identity_provider", "jp")
class JPIdentityProvider:
    """Identity provider of Japan: health-insurance enrollment of a household and the national
    identity (My Number card and insurance registration) of a person.
    """

    country = "JP"

    def assign_household(
        self,
        members: list[Any],
        rng: np.random.Generator,
        config: dict[str, Any],
    ) -> dict[str, InsuranceEnrollment]:
        """Assign each household member a Japanese insurance enrollment (employee insurance, national
        health insurance or the late-elderly scheme from the configured age) with the numbering
        rules described in the module docstring. Returns the enrollment by member id.
        """
        count("identity.jp.household")
        result: dict[str, InsuranceEnrollment] = {}
        payers = config.get("payers", {})

        # Issue #3142: age gates from identity.yaml ``age_gates``.
        late_elderly_age = int(config["age_gates"]["late_elderly_min_age"])
        non_elderly = [m for m in members if m.age < late_elderly_age]
        elderly = [m for m in members if m.age >= late_elderly_age]

        if non_elderly:
            scheme, subscriber = self._sample_scheme(non_elderly, config, rng)
            head = (
                subscriber if scheme == "employee" and subscriber is not None else max(non_elderly, key=lambda m: m.age)
            )
            insurer = self._insurer_for(scheme, payers, rng, head)
            symbol = generators.numeric_id(rng, 4)  # 記号 (employer for 社保 / 世帯 for 国保)
            base_member = generators.numeric_id(rng, 8 if scheme == "employee" else 6)
            # Head first, then dependents — branch numbers 01, 02, ...
            ordered = sorted(non_elderly, key=lambda m: (m is not head, -m.age, m.person_id))
            for i, m in enumerate(ordered, start=1):
                if scheme == "employee":
                    category = "employee" if m is head else "dependent"
                else:
                    category = "national"
                result[m.person_id] = InsuranceEnrollment(
                    country="JP",
                    category=category,
                    insurer_number=insurer,
                    member_id=base_member,
                    group_symbol=symbol,
                    branch_number=generators.branch_number(i),
                )

        for m in elderly:
            insurer = self._insurer_for("late_elderly", payers, rng, m)
            result[m.person_id] = InsuranceEnrollment(
                country="JP",
                category="late_elderly",
                insurer_number=insurer,
                member_id=generators.numeric_id(rng, 8),
                group_symbol=None,
                branch_number=None,
            )

        return result

    def assign_personal(
        self,
        member: Any,
        household_latent: float,
        rng: np.random.Generator,
        config: dict[str, Any],
    ) -> NationalIdentity:
        """Draw whether a member holds the My Number card and has registered it as the
        health-insurance card, from the age-banded rates of the configuration and a household-level
        latent value that correlates the household. Returns the person's national identity.
        """
        count("identity.jp.personal")
        icc = float(config.get("household_icc", 0.5))
        card_rate = _rate_for_age(config.get("card_holding_rate", {}), member.age)
        ins_rate = _rate_for_age(config.get("mynumber_insurance_rate", {}), member.age)

        has_card = self._sample_copula_decision(card_rate, household_latent, icc, rng)
        # マイナ保険証 registration requires holding the card. Registration among card
        # holders is an independent draw at the conditional rate ins_rate/card_rate, so the
        # population linked marginal = P(card)·P(reg|card) = ins_rate exactly (in expectation).
        # (Household clustering is still inherited via card holding.)
        cond = min(1.0, ins_rate / card_rate) if card_rate > 0 else 0.0
        linked = has_card and bool(rng.random() < cond)

        national_id = generators.my_number(rng) if config.get("generate_national_id", True) else None
        return NationalIdentity(
            country="JP",
            national_id=national_id,
            has_id_card=has_card,
            id_card_linked_to_insurance=linked,
        )

    # --- helpers -----------------------------------------------------------

    def _sample_scheme(
        self, non_elderly: list[Any], config: dict[str, Any], rng: np.random.Generator
    ) -> tuple[str, Any]:
        """Decide 被用者保険 (employee) vs 国保 (national) for the household.

        Occupation-driven: the working-age member most likely to be an employee becomes
        the 被保険者 (others 被扶養者). Falls back to an age-band distribution when no
        occupation table is configured. Returns (scheme, subscriber_or_None).

        Issue #923 §Fix 2: a minor (<18 by default) cannot legally hold the 被保険者
        slot. The occupation-driven path already restricts subscribers to working age
        (identity.yaml ``age_gates.working_min_age`` to ``late_elderly_min_age``), but
        the fallback path historically picked the oldest non-elderly household
        member — for all-minor households that produced 157 minors marked 被用者保険
        （被保険者） at p=10000. When no adult subscriber exists the household falls to
        国保 (`("national", None)`) so downstream categories become "national".
        """
        gates = config["age_gates"]
        primary_min_age = int(gates["primary_subscriber_min_age"])
        working_min_age = int(gates["working_min_age"])
        late_elderly_age = int(gates["late_elderly_min_age"])
        occ_prob = config.get("employee_probability_by_occupation", {})
        working = [m for m in non_elderly if working_min_age <= m.age < late_elderly_age and m.age >= primary_min_age]
        if occ_prob and working:
            default_p = float(config.get("default_employee_probability", 0.0))

            def emp_p(m: Any) -> float:
                return float(occ_prob.get(getattr(m, "occupation", "other"), default_p))

            cand = max(working, key=emp_p)
            return ("employee", cand) if rng.random() < emp_p(cand) else ("national", None)

        adults = [m for m in non_elderly if m.age >= primary_min_age]
        if not adults:
            # All-minor household: 国保 is the only legal fit (a child cannot be
            # the primary policyholder; they can only be 被扶養者 on an absent
            # parent's plan or covered by 国保 through the household).
            return ("national", None)
        head = max(adults, key=lambda m: m.age)
        dist = _rate_table_for_age(config.get("insurance_category_distribution", {}), head.age)
        p = float(dist.get("employee", 0.5)) if dist else 0.5
        return ("employee", head) if rng.random() < p else ("national", None)

    def _insurer_for(self, scheme: str, payers: dict[str, Any], rng: np.random.Generator, member: Any) -> str:
        """The scheme's 保険者番号 for ``member`` (name resolved at output).

        Issue #3015: 国民健康保険 and 後期高齢者医療 are run by the insurer of
        the residence (``resident_insurer_number``: municipality / 広域連合 of
        the member's prefecture and city), with no draw: these schemes used to
        have a single payer, whose pick drew nothing, so the stream keeps its
        shape. A residence no entry serves takes the scheme's first entry.
        Other schemes (被用者保険) draw a representative payer as before."""
        options = payers.get(scheme) or []
        if not options:
            return ""
        if any(o.get("prefecture") for o in options):
            resident = resident_insurer_number(
                self.country, scheme, str(getattr(member, "state", "") or ""), str(getattr(member, "city", "") or "")
            )
            return resident or str(options[0]["number"])
        choice = options[int(rng.integers(0, len(options)))]
        return str(choice["number"])

    def _sample_copula_decision(self, p: float, household_latent: float, icc: float, rng: np.random.Generator) -> bool:
        p = min(max(p, 1e-6), 1 - 1e-6)
        threshold = _NORM.inv_cdf(p)
        e = float(rng.standard_normal())
        latent = (icc**0.5) * household_latent + ((1.0 - icc) ** 0.5) * e
        return bool(latent < threshold)


def _rate_table_for_age(table: dict[str, dict[str, float]], age: int) -> dict[str, float]:
    """An age-banded distribution, through the shared age-band helper (Issue #2738)."""
    return dict(lookup_age_band(table, age, {}))
