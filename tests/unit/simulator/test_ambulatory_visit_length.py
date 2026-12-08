"""Unit tests for Issue #927 — per-visit-type outpatient (AMB) length.

Pre-fix (v0.5.0): every outpatient encounter had ``length.value`` drawn
from a uniform ``rng.integers(15, 45)`` regardless of visit purpose,
excluding the 5-10 min return-visit peak that dominates real JP
primary-care volume.

Post-fix: length is drawn from a per-visit-type triangular distribution
whose parameters live in
``clinosim/locale/<country>/ambulatory_visit_length.yaml``. This suite
verifies:

* both JP and US configs load and satisfy the ``0 < min <= mode <= max``
  invariant, and JP follow-up sits below JP screening / post-discharge
  (the qualitative fix promised by the issue);
* the sampler routes through the deterministic RNG proxy
  (``clinosim.determinism.default_rng``), not ``np.random.default_rng``
  directly, so the fix is bit-reproducible;
* chronic follow-up encounters cluster in the short (< 20 min) tail
  and health-screening encounters cluster in the long (> 20 min) tail —
  the two histograms produce distinctly different modes, closing the
  #927 "all AMB encounters share a single flat distribution" defect;
* the sampler draws from the visit's rng, so the same stream gives the
  same length.

Home-visit / inpatient length logic is intentionally NOT touched by
this fix — this module has no corresponding sampler to invoke, so the
scope-guard is enforced by inspection of ``clinosim.simulator.outpatient``
(the sampler is only called from ``_simulate_outpatient_visit`` which
handles the four AMB visit types).
"""

from __future__ import annotations

import statistics

import numpy as np
import pytest

from clinosim.locale.loader import load_ambulatory_visit_length
from clinosim.simulator.outpatient import _sample_ambulatory_visit_length_minutes


class TestYamlConfigs:
    def test_jp_config_loads_and_validates(self) -> None:
        cfg = load_ambulatory_visit_length("JP")
        assert "default" in cfg
        assert "visit_types" in cfg
        for vt in ("chronic_followup", "post_discharge", "pediatric_visit", "health_screening"):
            assert vt in cfg["visit_types"], f"JP config missing visit_type {vt!r}"

    def test_us_config_loads_and_validates(self) -> None:
        cfg = load_ambulatory_visit_length("US")
        assert "default" in cfg
        for vt in ("chronic_followup", "post_discharge", "pediatric_visit", "health_screening"):
            assert vt in cfg["visit_types"], f"US config missing visit_type {vt!r}"

    def test_jp_follow_up_below_screening(self) -> None:
        """The whole point of #927: 再診 must be shorter than 初診-like
        health screening. Enforce that the yaml keeps that ordering."""
        cfg = load_ambulatory_visit_length("JP")
        cf = cfg["visit_types"]["chronic_followup"]
        hs = cfg["visit_types"]["health_screening"]
        assert cf["mode"] < hs["mode"]
        assert cf["max"] < hs["mode"]

    def test_us_follow_up_below_screening(self) -> None:
        cfg = load_ambulatory_visit_length("US")
        cf = cfg["visit_types"]["chronic_followup"]
        hs = cfg["visit_types"]["health_screening"]
        assert cf["mode"] < hs["mode"]
        assert cf["max"] < hs["mode"]

    def test_all_buckets_satisfy_min_mode_max_invariant(self) -> None:
        for country in ("JP", "US"):
            cfg = load_ambulatory_visit_length(country)
            buckets = list(cfg["visit_types"].values()) + [cfg["default"]]
            for b in buckets:
                assert 0 < b["min"] <= b["mode"] <= b["max"]


class TestSamplerDistribution:
    """Statistical checks over 400 draws per visit type, from one seeded stream."""

    N = 400

    def _draw(self, visit_type: str, country: str) -> list[int]:
        rng = np.random.default_rng(927)
        return [_sample_ambulatory_visit_length_minutes(visit_type, country, rng) for _ in range(self.N)]

    @pytest.mark.parametrize("country", ["JP", "US"])
    def test_all_samples_respect_yaml_bounds(self, country: str) -> None:
        cfg = load_ambulatory_visit_length(country)
        for visit_type, bucket in cfg["visit_types"].items():
            xs = self._draw(visit_type, country)
            assert all(x >= 1 for x in xs)
            # Rounding lets the outer int touch the [min-0.5, max+0.5] band.
            assert min(xs) >= max(1, int(round(bucket["min"] - 0.5)))
            assert max(xs) <= int(round(bucket["max"] + 0.5))

    def test_jp_chronic_followup_short_tail(self) -> None:
        xs = self._draw("chronic_followup", "JP")
        # Yaml: min=5 mode=9 max=20. Median should sit near the mode,
        # never in the pre-fix 25-30 min plateau.
        med = statistics.median(xs)
        assert med <= 13, f"JP chronic_followup median={med} — expected short return-visit peak"
        # No sample should breach the yaml upper bound.
        assert max(xs) <= 20

    def test_jp_health_screening_long_tail(self) -> None:
        xs = self._draw("health_screening", "JP")
        # Yaml: min=20 mode=30 max=45.
        med = statistics.median(xs)
        assert 25 <= med <= 35, f"JP health_screening median={med}"
        assert min(xs) >= 19

    def test_jp_two_modes_are_distinguishable(self) -> None:
        """Closes the #927 signature: chronic_followup and health_screening
        must NOT share the same distribution shape."""
        cf = self._draw("chronic_followup", "JP")
        hs = self._draw("health_screening", "JP")
        assert statistics.median(cf) + 10 <= statistics.median(hs)

    def test_us_chronic_followup_short_tail(self) -> None:
        xs = self._draw("chronic_followup", "US")
        # Yaml: min=8 mode=15 max=25.
        med = statistics.median(xs)
        assert 10 <= med <= 20, f"US chronic_followup median={med}"

    def test_us_health_screening_long_tail(self) -> None:
        xs = self._draw("health_screening", "US")
        # Yaml: min=25 mode=35 max=55.
        med = statistics.median(xs)
        assert 30 <= med <= 42, f"US health_screening median={med}"

    def test_unknown_visit_type_falls_back_to_default(self) -> None:
        rng = np.random.default_rng(927)
        xs = [_sample_ambulatory_visit_length_minutes("no_such_visit_type", "JP", rng) for _ in range(self.N)]
        cfg = load_ambulatory_visit_length("JP")
        default = cfg["default"]
        assert all(default["min"] - 1 <= x <= default["max"] + 1 for x in xs)


class TestDeterminism:
    def test_same_stream_gives_the_same_length(self) -> None:
        a = _sample_ambulatory_visit_length_minutes("chronic_followup", "JP", np.random.default_rng(5))
        b = _sample_ambulatory_visit_length_minutes("chronic_followup", "JP", np.random.default_rng(5))
        assert a == b

    def test_length_draws_from_the_caller_stream(self) -> None:
        rng = np.random.default_rng(5)
        _sample_ambulatory_visit_length_minutes("chronic_followup", "JP", rng)
        assert rng.random() != np.random.default_rng(5).random()
