"""Judges the dose of a chemotherapy visit that follows the blood count of the day: some regimens tie
the dose of a cycle day to the neutrophil and platelet counts, and this module applies the count
bands to give the dose level, how it carries to the next cycle and how long a delayed Day 1 waits
for a re-check. It draws no random number and sets chemotherapy doses in the generated data.

The dose of a chemotherapy visit that follows the blood count of the day (Issue #4665).

Some regimens tie the dose of a cycle day to that day's neutrophil and platelet
counts (GemNabP: the ABRAXANE label's Table 4 and the アブラキサン insert's C法
table). ``chemo_regimens.yaml`` ``count_dose_rule`` gives, per country, the
rulesets (the drugs each governs, the count bands, the dose level of each band
on Day 8 and on Day 15 by the Day-8 band, the dose of each level); this module
judges a visit against them. It also states how a dose level carries to the next cycle and how
long a delayed Day 1 waits for its re-check (Issue #4689). It draws no randomness and states no
constant.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

__all__ = [
    "CountDose",
    "WITHHOLD",
    "carried_level",
    "decide_count_dose",
    "any_delay",
    "recheck_days",
    "rulesets_for",
    "visit_counts",
    "with_carried_level",
]

WITHHOLD = "withhold"
_DAY_1 = 1
_DAY_8 = 8
_DAY_15 = 15


@dataclass(frozen=True)
class CountDose:
    """The decision of one ruleset at one visit: the count ``band`` the day's counts fall in
    (``""`` on Day 1 and when no count is resulted), the dose ``level`` (0 the full dose, 1 and 2
    the label's reduced levels, ``None`` no dose given) and ``reason`` of a dose not given:
    ``"delay"`` (Day 1) or ``"withhold"`` (Day 8 and 15)."""

    band: str
    level: int | None
    reason: str = ""


def rulesets_for(rule: Mapping[str, Any], country: str) -> list[dict[str, Any]]:
    """The rulesets of ``country`` (``US`` for any country without its own) of a regimen's
    ``count_dose_rule``."""
    return list(rule.get(country.upper()) or rule.get("US") or [])


def visit_counts(rule: Mapping[str, Any], lab_results: Sequence[Any]) -> dict[str, float]:
    """The counts (cells/mm3) a visit resulted, by the analyte names of ``rule["analytes"]``; an
    analyte the visit did not result is absent."""
    by_lab = {str(getattr(r, "lab_name", "")): getattr(r, "value", None) for r in lab_results}
    counts: dict[str, float] = {}
    for analyte, spec in (rule.get("analytes") or {}).items():
        value = by_lab.get(str(spec.get("lab")))
        if isinstance(value, (int, float)):
            counts[analyte] = float(value) * float(spec.get("factor") or 1)
    return counts


def _band(ruleset: Mapping[str, Any], counts: Mapping[str, float]) -> str:
    """The first band (best first) whose every minimum the resulted counts meet; an analyte that
    was not resulted is not judged."""
    for band in ruleset["bands"]:
        if all(counts[a] >= low for a, low in (band.get("min") or {}).items() if a in counts):
            return str(band["name"])
    return str(ruleset["bands"][-1]["name"])


def decide_count_dose(
    ruleset: Mapping[str, Any], day: int, counts: Mapping[str, float], day8_band: str | None = None
) -> CountDose:
    """The dose of ``ruleset``'s drugs on cycle ``day`` for ``counts``. ``day8_band`` is the band
    of the cycle's Day 8 (``None`` when it was not seen: taken as the best band). A day the
    ruleset does not govern, or a visit with none of the rule's counts, gives the full dose."""
    if day == _DAY_1:
        below = any(a in counts and counts[a] < low for a, low in (ruleset.get("day1_min") or {}).items())
        return CountDose("", None, "delay") if below else CountDose("", 0)
    band = _band(ruleset, counts)
    if day == _DAY_8:
        level = ruleset["day8"][band]
    elif day == _DAY_15:
        best = str(ruleset["bands"][0]["name"])
        level = ruleset["day15"][day8_band or best][band]
    else:
        return CountDose("", 0)
    if level == WITHHOLD:
        return CountDose(band, None, "withhold")
    return CountDose(band, int(level))


def carried_level(levels_by_cycle: Mapping[int, int], cycle: int) -> int:
    """The dose level a ``cycle`` starts from: the level of the last dose given in the latest
    earlier cycle that gave one (``levels_by_cycle``: cycle -> that level), 0 (full dose) when no
    earlier cycle gave a dose. The label's Table 4 has no row that raises a level at the start of a
    cycle, so the level a toxicity left stands."""
    earlier = [c for c in levels_by_cycle if c < cycle]
    return int(levels_by_cycle[max(earlier)]) if earlier else 0


def with_carried_level(decision: CountDose, carried: int, ruleset: Mapping[str, Any]) -> CountDose:
    """``decision`` for a cycle that starts ``carried`` levels down: a dose given is stepped down
    by the carried levels on top of the level the table states for the day (Table 4 words each
    reduction from the Day-1 or Day-8 dose), up to the lowest level the ruleset has (the label's
    "if additional dose reduction required: discontinue" is not modelled); a day with no dose
    stays so."""
    if decision.level is None or not carried:
        return decision
    lowest = max((int(k) for k in (ruleset.get("dose_levels") or {})), default=0)
    return CountDose(decision.band, min(decision.level + carried, lowest), decision.reason)


def any_delay(decisions: Mapping[str, CountDose]) -> bool:
    """Whether any ruleset delays a Day-1 dose (a combination regimen is delayed as a whole)."""
    return any(d.reason == "delay" for d in decisions.values())


def recheck_days(rule: Mapping[str, Any]) -> int:
    """The days a delayed Day 1 waits for its re-check (``recheck_days`` of the rule)."""
    return int(rule.get("recheck_days") or 0)
