"""Disease protocol loader and data structures."""

from __future__ import annotations

import re
from functools import cache, lru_cache
from pathlib import Path
from typing import Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from clinosim.codes.icd10 import is_icd10_shaped
from clinosim.countries import country_slot
from clinosim.country_profile import supported_countries
from clinosim.datafiles import load_data_yaml
from clinosim.modules.disease.protocol_blocks import (
    EscalationType,
    FirstLineSelect,
    validate_blocks,
    validate_course_archetype_blocks,
)
from clinosim.modules.disease.traits import DiseaseTraits, validate_traits

# reference_data is in the same package: clinosim/modules/disease/reference_data/
_HERE = Path(__file__).resolve().parent
_REF_DIR = _HERE / "reference_data"


# ---------------------------------------------------------------------------
# Drug-block route fallback validation (Issue #455)
# ---------------------------------------------------------------------------
#
# Two readers in `clinosim/simulator/inpatient.py` substitute a route when a
# drug entry omits the `route` key. Each substitutes a different default:
#
#   drugs.discharge_oral -> "PO"   (`build_discharge_rx._append_item`)
#   drugs.escalation     -> "IV"   (escalation order placement)
#
# The substitution is a grounded inference for most entries — `discharge_oral`
# is named "oral" and its doses usually say `PO`; `escalation` doses usually say
# `IV`. It becomes a FALSE ASSERTION only when the entry's own dose string names
# a route set that EXCLUDES the fallback (e.g. `2000IU SC daily` under `PO`).
#
# The check is therefore fallback-RELATIVE. A non-relative rule ("dose contains a
# non-oral token") would reject 38 shipped `escalation` entries whose dose says
# `IV` under an `IV` fallback — cases where the fallback is producing the right
# answer.
#
# Blocks absent from this table are NOT validated, deliberately:
#   * `first_line` has a reader but substitutes "" (no assertion to contradict).
#   * `post_op` / `alternative_penicillin_allergy` / `mrsa_coverage` /
#     `hyperkalemia_management` / `alternative_beta_blocker_contraindicated`
#     have ZERO Python readers (Issue #437 dead-data class) — no fallback exists,
#     so there is nothing to contradict, and validating them would fail the build
#     for data that never reaches output.
# Adding a third substituting reader means adding it here in the same change.
DRUG_BLOCK_ROUTE_FALLBACKS: dict[str, str] = {
    "discharge_oral": "PO",
    "escalation": "IV",
}

# Route abbreviations that appear inside free-text `dose` strings.
#
# PO is included deliberately, as a *forward* defense — it changes no verdict today.
# The fallback-relative test asks "is the fallback among the routes this dose names",
# so a dose that names the fallback ALONGSIDE another route must not read as a
# contradiction. Dual-route doses do exist in the corpus — e.g.
# `hyperkalemia_management` `15-30g PO or PR`, `first_line` `20-40mg IV or PO daily`,
# `alternative_penicillin_allergy` `500mg IV or PO daily` — but none currently sit in
# a block listed in DRUG_BLOCK_ROUTE_FALLBACKS, so measured impact is 0 entries
# (verified: 0 of the 123 route-less entries in the checked blocks name more than one
# route, and 0 change verdict if PO is dropped from this tuple). The tuple stays
# PO-inclusive so that a dual-route dose landing in a checked block later — or a
# currently-dead block gaining a reader and a fallback — cannot be mis-flagged.
ROUTE_DOSE_TOKENS: tuple[str, ...] = (
    "PO",
    "IV",
    "SC",
    "IM",
    "SL",
    "PR",
    "NG",
    "TD",
    "INH",
    "NEB",
)

# Word boundaries are load-bearing. Substring matching false-positives on 10
# shipped entries: 9 PRN (as-needed) doses where `PR` sits inside `PRN`, and one
# `NG` inside "remaining days of 5-day course". That is the same defect class as
# the `determine_route` substring flaw (`"IV" in "Rivaroxaban"`), so this guard
# must not reintroduce it — see
# tests/unit/modules/disease/test_discharge_oral_route_integrity.py negative cases.
_ROUTE_DOSE_RE = re.compile(r"\b(" + "|".join(ROUTE_DOSE_TOKENS) + r")\b", re.IGNORECASE)


def _country_keys() -> tuple[str, ...]:
    """The country keys a disease YAML block may carry (``japan`` / ``us``):
    one per supported country, in the disease-YAML spelling."""
    return tuple(country_slot(c, scheme="legacy_japan") for c in supported_countries())


def dose_route_tokens(dose: str) -> set[str]:
    """Return the uppercased route abbreviations named in a free-text dose string.

    Word-boundary matched, so `PRN` yields no `PR` and `remaining` yields no `NG`.
    Returns an empty set when the dose names no route (e.g. "Resume or initiate
    controller therapy") — silence is not a contradiction.
    """
    return {m.upper() for m in _ROUTE_DOSE_RE.findall(dose or "")}


def dose_contradicts_fallback(dose: str, fallback: str) -> bool:
    """True when the dose string names route(s) and the fallback is not among them.

    A dose naming no route at all never contradicts: the block name remains the
    only evidence and the fallback is the best available inference.
    """
    named = dose_route_tokens(dose)
    return bool(named) and (fallback or "").upper() not in named


def _validate_drug_route_vocabulary(disease_id: str, data: dict[str, Any]) -> None:
    """Fail loudly when a disease YAML author uses a route value that isn't in
    the canonical / alias / by-design set (Issue #458).

    Pre-fix: `ROUTE_SNOMED.get(route)` silently returned None for unknown
    values and the FHIR builder emitted `{"text": VALUE}` with no coding —
    the PR-90 silent-no-op class explicitly documented in CLAUDE.md §
    "Import-time canonical-constants validation". Adding a new value in a
    disease YAML would ship broken FHIR with no error until an audit ran.

    Delegates to `validate_yaml_route_value` so the recognized set stays
    single-sourced in `clinosim/codes/route.py`.
    """
    from clinosim.codes.route import iter_route_values, validate_yaml_route_value

    for raw in iter_route_values(data):
        validate_yaml_route_value(raw, source=f"disease {disease_id!r}")
    from clinosim.codes.frequency import iter_frequency_values, validate_yaml_frequency_label

    for raw in iter_frequency_values(data):
        validate_yaml_frequency_label(raw, source=f"disease {disease_id!r}")


# ---------------------------------------------------------------------------
# Drug-block duration_days fallback validation (Issue #462)
# ---------------------------------------------------------------------------
#
# `build_discharge_rx._append_item` substitutes `duration_days = 7` when a
# `discharge_oral` entry omits the field. That fallback is a grounded inference
# for daily-dosed drugs where "7 days = 1 week supply" is a defensible default.
#
# It becomes a FALSE ASSERTION when the entry's dose string names an
# administration interval **longer than one week** — a `q6months` dose gets 0
# doses in a 7-day supply, a `weekly` dose gets exactly 1 when a typical
# prescription supply is 3 months. Sibling to the route-fallback check
# (`_validate_drug_route_consistency`); same "空欄は無知、誤った断言は虚偽"
# principle: silence in the dose is acceptable (fallback = best guess), but a
# dose that names a long interval contradicts the 7-day default.
#
# Detection is conservative — only intervals unambiguously > 1 week fire.
# Daily / BID / TID / q4-6h etc. remain valid under the 7-day fallback.
_LONG_INTERVAL_RE = re.compile(
    r"\b(weekly|monthly|q\s*\d+\s*(weeks?|months?|weekly|monthly))\b",
    re.IGNORECASE,
)


def dose_names_long_interval(dose: str) -> bool:
    """True when the dose string names an administration interval > 1 week.

    Fires on: `weekly`, `monthly`, `q<N>weeks`, `q<N>months` (case-insensitive).
    Does NOT fire on: daily / BID / TID / q<N>h — those are within the 7-day
    fallback envelope. Returns False for empty / silence-only doses.
    """
    return bool(_LONG_INTERVAL_RE.search(dose or ""))


def _validate_no_inline_jp_drug_codes(disease_id: str, node: Any) -> None:
    """Reject ``code_yj`` anywhere in a disease YAML (Issue #2351).

    JP drug codes come from the drug catalog by drug and route
    (``clinosim.codes.drugs.jp_drug_code``); an inline code would be a second
    source that drifts from it.
    """
    if isinstance(node, dict):
        if "code_yj" in node:
            raise ValueError(
                f"disease {disease_id!r}: drug entry {node.get('drug_name', '')!r} carries code_yj; "
                "JP drug codes come from codes/data/drugs.yaml (Issue #2351)"
            )
        for value in node.values():
            _validate_no_inline_jp_drug_codes(disease_id, value)
    elif isinstance(node, list):
        for item in node:
            _validate_no_inline_jp_drug_codes(disease_id, item)


def _validate_drug_block_duration_days(disease_id: str, drugs: dict[str, Any]) -> None:
    """Fail loudly when a `discharge_oral` entry's dose names a long interval but
    omits `duration_days`, forcing the reader to substitute the 7-day fallback.

    Load-time (not runtime) on purpose — same rationale as
    `_validate_drug_route_consistency`. Sibling check; scoped to `discharge_oral`
    because that is the only block whose reader (`_append_item`) substitutes a
    numeric `duration_days` default. Escalation orders carry their own duration
    semantics (drip / titration) and are not covered here.
    """
    if not isinstance(drugs, dict):
        return
    block = drugs.get("discharge_oral")
    if not isinstance(block, dict):
        return
    offenders: list[str] = []
    for country_key in _country_keys():
        entries = block.get(country_key) or []
        if isinstance(entries, dict):
            entries = [entries]
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict) or "duration_days" in entry:
                continue
            dose = str(entry.get("dose", "") or "")
            if dose_names_long_interval(dose):
                offenders.append(
                    f"  drugs.discharge_oral.{country_key}: drug={entry.get('drug_name', '')!r} "
                    f"dose={dose!r} names an interval longer than the 7-day fallback "
                    f"but omits `duration_days`, so the reader would substitute `7`."
                )
    if offenders:
        raise ValueError(
            f"disease {disease_id!r}: dose string names a long administration interval "
            f"but no `duration_days` is declared (Issue #462). Declare an explicit "
            f"`duration_days` on each entry below so the reader does not assert a "
            f"7-day supply that contradicts the dose interval:\n" + "\n".join(offenders)
        )


def _validate_drug_route_consistency(disease_id: str, drugs: dict[str, Any]) -> None:
    """Fail loudly when an absent-`route` entry's dose contradicts its block fallback.

    Load-time (not runtime) on purpose: the data is entirely YAML-sourced, so every
    offender is decidable before a single patient is simulated. Raising inside the
    per-patient `_append_item` path would surface the same defect only once the
    offending disease happened to be drawn.

    Issue #455: PR #457 fixed 4 entries but its sweep keyed on drug-NAME words, so
    Enoxaparin / Denosumab (whose route lives only in the dose string) were missed.
    """
    if not isinstance(drugs, dict):
        return
    offenders: list[str] = []
    for block_name, fallback in DRUG_BLOCK_ROUTE_FALLBACKS.items():
        block = drugs.get(block_name)
        if not isinstance(block, dict):
            continue
        for country_key in _country_keys():
            entries = block.get(country_key) or []
            if isinstance(entries, dict):
                entries = [entries]
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if not isinstance(entry, dict) or "route" in entry:
                    continue
                dose = str(entry.get("dose", "") or "")
                if dose_contradicts_fallback(dose, fallback):
                    offenders.append(
                        f"  drugs.{block_name}.{country_key}: drug={entry.get('drug_name', '')!r} "
                        f"dose={dose!r} names route(s) {sorted(dose_route_tokens(dose))} "
                        f"but omits `route`, so the reader would assert route={fallback!r}"
                    )
    if offenders:
        raise ValueError(
            f"disease {disease_id!r}: dose string contradicts the absent-`route` fallback "
            f"(Issue #455). Declare an explicit `route` on each entry below:\n" + "\n".join(offenders)
        )


# ---------------------------------------------------------------------------
# Localized dose instruction key typo defense (Issue #476)
# ---------------------------------------------------------------------------
#
# `DiseaseProtocol.drugs` is `dict[str, Any]`, so `extra="forbid"` on the model
# does NOT guard drug-entry keys — a typo like `dose_jp` (instead of `dose_ja`)
# is silently swallowed by the reader's `.get("dose_ja", "")`. This validator
# catches the specific typos most likely to trip up authors extending the
# Issue #476 pattern to new drug entries.
# The authored instruction text is the language map `dose_text: {en, ja}`
# (Issue #2508); the former `dose_ja` / `dose_en` keys and their likely typos
# are rejected with a pointer to it.
_LOCALIZED_DOSE_KEY_TYPOS: dict[str, str] = {
    "dose_ja": "dose_text.ja",
    "dose_en": "dose_text.en",
    "dose_jp": "dose_text.ja",
    "dose_us": "dose_text.en",
    "dose_english": "dose_text.en",
    "dose_japanese": "dose_text.ja",
    "ja_dose": "dose_text.ja",
    "en_dose": "dose_text.en",
}


# ---------------------------------------------------------------------------
# drugs.escalation type signal validation (Issue #460)
# ---------------------------------------------------------------------------
#
# `drugs.escalation[*]` may declare an explicit `type` field to signal whether
# the entry is a medication order or a procedure order. When present, the value
# must be exactly `"medication"` or `"procedure"` (Layer 1 in this module).
#
# Consumed by `clinosim/simulator/inpatient.py` via
# `classify_escalation_treatment`, which routes on `type` in preference to the
# text-substring keyword fallback. Design:
# `docs/history/specs-archive/2026-08-07-drugs-escalation-procedure-signal-design.md`.
#
# Layers 2 (legacy marker reject) and 3 (`type=procedure` + `route` reject) are
# added in a follow-up commit after the 3 shipped YAMLs are migrated.
_ALLOWED_ESCALATION_TYPES: frozenset[str] = frozenset(get_args(EscalationType))

# Issue #3274: ``drugs.first_line.select`` says how the entries are given.
# ``all`` (the default): every entry is ordered. ``one_of``: the entries are
# alternatives in order of preference; the drug-safety gate gives the first
# one that passes (``order.engine.first_line_alternative_groups``).
FIRST_LINE_SELECT_ALL = "all"
FIRST_LINE_SELECT_ONE_OF = "one_of"
_FIRST_LINE_SELECTS: frozenset[str] = frozenset(get_args(FirstLineSelect))
assert _FIRST_LINE_SELECTS == {FIRST_LINE_SELECT_ALL, FIRST_LINE_SELECT_ONE_OF}


def validate_first_line_select(disease_id: str, drugs: dict[str, Any]) -> None:
    """Fail loudly on an unknown ``drugs.first_line.select`` value (Issue #3274)."""
    block = drugs.get("first_line") if isinstance(drugs, dict) else None
    if not isinstance(block, dict) or "select" not in block:
        return
    if block["select"] not in _FIRST_LINE_SELECTS:
        raise ValueError(
            f"disease {disease_id!r}: drugs.first_line.select={block['select']!r} is not one of "
            f"{sorted(_FIRST_LINE_SELECTS)}"
        )


def _validate_criteria_step_down(where: str, entry: dict[str, Any], siblings: list[Any]) -> None:
    """Issue #4112: ``step_down_criteria`` names a criteria set of ``antibiotic_step_down.yaml`` and
    comes with the oral ``step_down``; ``stop_with_step_down`` is the companion of an entry that
    has them (and has no oral drug of its own)."""
    from clinosim.modules.order.antibiotic_step_down import load_antibiotic_step_down_rules

    if entry.get("stop_with_step_down"):
        if entry.get("step_down") or entry.get("step_down_criteria"):
            raise ValueError(f"{where}: stop_with_step_down has no oral drug or criteria of its own")
        if not any(isinstance(e, dict) and e.get("step_down_criteria") for e in siblings):
            raise ValueError(f"{where}: stop_with_step_down needs a first_line entry with step_down_criteria")
        return
    if entry["step_down_criteria"] not in load_antibiotic_step_down_rules().criteria:
        raise ValueError(f"{where}: unknown step_down_criteria {entry['step_down_criteria']!r}")
    if not entry.get("step_down"):
        raise ValueError(f"{where}: step_down_criteria needs the oral step_down drug")


def validate_first_line_step_down(disease_id: str, drugs: dict[str, Any]) -> None:
    """Fail loudly on a ``drugs.first_line`` (or ``antibiotics_if_infectious``) entry whose ``step_down`` (Issue
    #4113) names no oral ``drugs.discharge_oral`` entry with ``duration_days``
    of its country, or that states no ``duration_days`` of its own (the
    switch follows the stated end of the course)."""
    from clinosim.modules.order.step_down import step_down_entry

    if not isinstance(drugs, dict):
        return
    # Issue #4716: an ``antibiotics_if_infectious`` entry names the step-down of a course a course
    # archetype starts.
    slots = [
        (name, country, entries)
        for name in ("first_line", "antibiotics_if_infectious")
        if isinstance(drugs.get(name), dict)
        for country, entries in drugs[name].items()
    ]
    for name, country, entries in slots:
        for entry in [entries] if isinstance(entries, dict) else entries if isinstance(entries, list) else []:
            if not isinstance(entry, dict):
                continue
            where = f"disease {disease_id!r}: drugs.{name}.{country} {entry.get('drug_id')!r}"
            if entry.get("step_down_criteria") or entry.get("stop_with_step_down"):
                _validate_criteria_step_down(where, entry, entries if isinstance(entries, list) else [entries])
            if not entry.get("step_down"):
                continue
            if entry.get("step_down_criteria"):
                # Issue #4112: the course has no stated end; the criteria end it.
                if entry.get("duration_days"):
                    raise ValueError(f"{where}: step_down_criteria and duration_days are two ends of one course")
            elif not entry.get("duration_days"):
                raise ValueError(f"{where}: a step_down follows a course with duration_days")
            oral = step_down_entry(drugs, country, str(entry["step_down"]))
            if oral is None or str(oral.get("route", "PO")).upper() != "PO" or not oral.get("duration_days"):
                raise ValueError(
                    f"{where}: step_down {entry['step_down']!r} names no oral discharge_oral entry "
                    "with duration_days of the country"
                )


def validate_first_line_schedule(disease_id: str, drugs: dict[str, Any]) -> None:
    """Fail loudly on a ``drugs.first_line`` entry with a ``schedule`` (Issue
    #4048) that also names a ``step_down`` or sits in a ``select: one_of``
    block: the steps are orders of their own, so the two ways of replacing an
    order would meet on the same entry."""
    block = drugs.get("first_line") if isinstance(drugs, dict) else None
    if not isinstance(block, dict):
        return
    for country, entries in block.items():
        for entry in [entries] if isinstance(entries, dict) else entries if isinstance(entries, list) else []:
            if not isinstance(entry, dict) or not entry.get("schedule"):
                continue
            where = f"disease {disease_id!r}: drugs.first_line.{country} {entry.get('drug_id')!r}"
            if entry.get("step_down") or entry.get("duration_days"):
                raise ValueError(f"{where}: a schedule replaces step_down and duration_days")
            if block.get("select") == FIRST_LINE_SELECT_ONE_OF:
                raise ValueError(f"{where}: a schedule is not supported in a select: one_of block")


def _validate_escalation_type_signal(disease_id: str, drugs: dict[str, Any]) -> None:
    """3-layer validation of drugs.escalation[*] entries (Issue #460).

    Layer 1: `type` field, if present, must be one of {"medication", "procedure"}.
    Layer 2: pre-Issue-460 legacy marker `code_rxnorm: "procedure"|"N/A"`
             must be replaced with explicit
             `type: "procedure"` (the marker was YAML-author signal that the
             pre-refactor code did not read).
    Layer 3: `type: "procedure"` MUST NOT co-occur with a `route:` field.
             Procedure resource has no `route`; carrying one is a semantic
             contradiction that would confuse a downstream reader.
    """
    if not isinstance(drugs, dict):
        return
    escalation = drugs.get("escalation")
    if not isinstance(escalation, dict):
        return
    for country_key, entries in escalation.items():
        entry_list = entries if isinstance(entries, list) else [entries]
        for entry in entry_list:
            if not isinstance(entry, dict):
                continue
            drug_label = entry.get("drug_name") or entry.get("procedure", "")
            type_signal = entry.get("type")

            # Layer 1
            if type_signal is not None and type_signal not in _ALLOWED_ESCALATION_TYPES:
                raise ValueError(
                    f"drugs.escalation entry in disease {disease_id!r} has invalid "
                    f"type={type_signal!r} (country {country_key!r}, drug "
                    f"{drug_label!r}). Allowed: {sorted(_ALLOWED_ESCALATION_TYPES)}"
                )

            # Layer 2
            code_rxnorm = entry.get("code_rxnorm", "")
            if code_rxnorm in ("procedure", "N/A"):
                raise ValueError(
                    f"drugs.escalation entry in disease {disease_id!r} carries a "
                    f"legacy non-code marker (code_rxnorm={code_rxnorm!r}) at country {country_key!r}, "
                    f'drug {drug_label!r}. Migrate to `type: "procedure"` and '
                    f"remove the marker (Issue #460)"
                )

            # Layer 3
            if type_signal == "procedure" and entry.get("route"):
                raise ValueError(
                    f"drugs.escalation entry in disease {disease_id!r} with "
                    f'type="procedure" must not carry a `route` field '
                    f"(Procedure resource has no route). Remove `route` from entry "
                    f"at country {country_key!r}, drug {drug_label!r}"
                )


# No protocol drug may be given by name alone (Issue #2436 removed the last
# exemption, continuous-IV insulin).
_NAME_ONLY_DRUG_EXEMPT: frozenset[str] = frozenset()


def _validate_no_name_only_drug(disease_id: str, node: Any, path: str = "") -> None:
    """Every `drug:` entry names a catalog drug through `drug_id` (Issue #2424).

    Procedures use `procedure:`, blood products `blood_product:`; a `drug:`
    without `drug_id` is an uncatalogued name and is rejected at load.
    """
    if isinstance(node, dict):
        name = node.get("drug_name")
        if isinstance(name, str) and not node.get("drug_id") and name not in _NAME_ONLY_DRUG_EXEMPT:
            raise ValueError(
                f"disease {disease_id!r}: protocol entry {path or '<root>'} names drug {name!r} without a "
                "drug_id. Use `drug_id` (add the drug to codes/data/drugs.yaml if missing), or "
                "`procedure:` / `blood_product:` for a non-drug item"
            )
        for key, value in node.items():
            _validate_no_name_only_drug(disease_id, value, f"{path}.{key}" if path else str(key))
    elif isinstance(node, list):
        for i, item in enumerate(node):
            _validate_no_name_only_drug(disease_id, item, f"{path}[{i}]")


def _validate_supportive_drug_identity(disease_id: str, node: Any, path: str = "") -> None:
    """A supportive ``IV_fluid`` line names its fluid through ``drug_id`` (Issue #4398).

    The order of a supportive line is named ``"<type>: <detail>"``; its drug
    must come from a declared catalog id, never from a catalog name found inside
    the free-text detail ("NS with thiamine given first" is saline, not
    thiamine). A ``drug_id`` on any supportive line must be a catalog drug, and
    an ``IV_fluid`` line's must be an electrolyte solution. An ``IV_fluid`` line
    also states its ``regimen`` (``maintenance_iv_fluid.yaml`` ``fluid_regimens``),
    which the maintenance-fluid stop rule reads in place of the order's name. A
    line's optional ``frequency`` is a known frequency token (Issue #4335), and a
    medication line that declares no drug names at most one catalog drug (Issue #4425).
    """
    from clinosim.codes.drugs import drug_classes, drugs_named, get_drug
    from clinosim.locale.loader import load_frequency_tokens
    from clinosim.modules.order.engine import supportive_detail_raw
    from clinosim.modules.order.maintenance_iv_fluid import load_maintenance_iv_fluid_rules
    from clinosim.modules.order.treatment_classifier import classify_inpatient_supportive
    from clinosim.types.encounter import OrderType

    if isinstance(node, dict):
        supportive = node.get("supportive")
        if isinstance(supportive, list):
            for i, item in enumerate(supportive):
                if not isinstance(item, dict):
                    continue
                where = f"{path}.supportive[{i}]" if path else f"supportive[{i}]"
                declared = item.get("drug_id")
                if item.get("type") == "IV_fluid" and not declared:
                    raise ValueError(
                        f"disease {disease_id!r}: {where} (IV_fluid: {item.get('detail')!r}) declares no drug_id; "
                        "name its fluid (normal_saline, lactated_ringer_solution), the order's drug is not read "
                        "from the detail text (Issue #4398)"
                    )
                if not declared:
                    # Issue #4425: a supportive line is one order. A medication line that names two
                    # catalog drugs would order the first with the dose and cadence of the second.
                    for text in (item.get("detail") or "", *(item.get("locale_detail") or {}).values()):
                        detail = supportive_detail_raw({"detail": text}, "US")
                        if classify_inpatient_supportive(detail, str(item.get("type") or "")) != OrderType.MEDICATION:
                            continue
                        named = drugs_named(detail)
                        if len(named) > 1:
                            raise ValueError(
                                f"disease {disease_id!r}: {where} ({item.get('type')}: {text!r}) names {len(named)} "
                                f"drugs {list(named)}; one supportive line is one order with its own dose, route and "
                                "frequency: write one line per drug (Issue #4425)"
                            )
                if item.get("frequency") and str(item["frequency"]).lower() not in load_frequency_tokens():
                    raise ValueError(
                        f"disease {disease_id!r}: {where} frequency {item['frequency']!r} is not a token of "
                        "codes/data/frequency-tokens.yaml (Issue #4335)"
                    )
                if declared and get_drug(str(declared)) is None:
                    raise ValueError(f"disease {disease_id!r}: {where} drug_id {declared!r} is not in the drug catalog")
                if (
                    item.get("type") == "IV_fluid"
                    and item.get("regimen") not in load_maintenance_iv_fluid_rules().fluid_regimens
                ):
                    raise ValueError(
                        f"disease {disease_id!r}: {where} (IV_fluid: {item.get('detail')!r}) states regimen "
                        f"{item.get('regimen')!r}, not one of {list(load_maintenance_iv_fluid_rules().fluid_regimens)} "
                        "(maintenance_iv_fluid.yaml fluid_regimens); the maintenance-fluid stop rule reads it "
                        "(Issue #4398)"
                    )
                if item.get("type") == "IV_fluid" and "electrolyte_solution" not in drug_classes(str(declared)):
                    raise ValueError(
                        f"disease {disease_id!r}: {where} IV_fluid drug_id {declared!r} is not an electrolyte solution"
                    )
        for key, value in node.items():
            _validate_supportive_drug_identity(disease_id, value, f"{path}.{key}" if path else str(key))
    elif isinstance(node, list):
        for i, item in enumerate(node):
            _validate_supportive_drug_identity(disease_id, item, f"{path}[{i}]")


def _validate_discharge_dose_schema(disease_id: str, drugs: dict[str, Any]) -> None:
    """Fail loudly on a malformed `home_dose` / `start_dose` of a `discharge_oral`
    entry (Issues #3461, #3462).

    ``home_dose: resume`` continues the patient's home regimen of the drug and
    needs a ``start_dose`` for a patient without one. ``start_dose`` is either a
    structured ``{dose, route?, frequency?}`` whose dose is a number with a unit,
    or ``{rule: <name>}`` of ``insulin_initiation.yaml``. An entry whose dose is
    empty must say how the dose is resolved (``start_dose``) or carry an
    authored ``dose_text``.
    """
    from clinosim.modules.order.insulin_initiation import START_DOSE_RULES

    if not isinstance(drugs, dict):
        return
    block = drugs.get("discharge_oral")
    if not isinstance(block, dict):
        return
    problems: list[str] = []
    for country_key in _country_keys():
        entries = block.get(country_key) or []
        if isinstance(entries, dict):
            entries = [entries]
        for entry in entries if isinstance(entries, list) else []:
            if not isinstance(entry, dict):
                continue
            where = f"drugs.discharge_oral.{country_key}: drug={entry.get('drug_id') or entry.get('drug_name')!r}"
            start = entry.get("start_dose")
            home = entry.get("home_dose")
            if home is not None and home != "resume":
                problems.append(f"  {where} home_dose must be 'resume', got {home!r}")
            if home == "resume" and start is None:
                problems.append(f"  {where} home_dose: resume needs a start_dose for a patient without a home supply")
            if start is None:
                if entry.get("dose") == "" and not entry.get("dose_text"):
                    problems.append(f"  {where} has an empty dose and neither start_dose nor dose_text")
                continue
            if not isinstance(start, dict):
                problems.append(f"  {where} start_dose must be a mapping")
                continue
            extra = set(start) - {"dose", "route", "frequency", "rule"}
            if extra:
                problems.append(f"  {where} start_dose has unknown key(s) {sorted(extra)}")
            if "rule" in start:
                if start["rule"] not in START_DOSE_RULES:
                    problems.append(
                        f"  {where} start_dose rule {start['rule']!r} is not one of {sorted(START_DOSE_RULES)}"
                    )
                if set(start) - {"rule"}:
                    problems.append(f"  {where} start_dose with a rule carries nothing else")
            elif not re.match(
                r"^\d+(?:\.\d+)?\s*(?:mcg|mg|g|U|units?|IU|mL)\b", str(start.get("dose", "") or ""), re.I
            ):
                problems.append(f"  {where} start_dose.dose {start.get('dose')!r} is not a numeric dose with a unit")
    if problems:
        raise ValueError(
            f"disease {disease_id!r}: invalid discharge dose resolution (Issues #3461, #3462):\n" + "\n".join(problems)
        )


def _validate_drug_entry_localized_dose_keys(disease_id: str, drugs: dict[str, Any]) -> None:
    """Fail loudly on the former `dose_ja` / `dose_en` keys and their likely
    typos — the authored instruction is `dose_text: {en, ja}` (Issues #476, #2508).

    Load-time (not runtime) on purpose: the data is entirely YAML-sourced,
    so every offender is decidable before a single patient is simulated.
    Same class as `_validate_drug_route_consistency` / `_validate_drug_block_duration_days`.
    """
    if not isinstance(drugs, dict):
        return
    offenders: list[str] = []
    for block_name, block in drugs.items():
        if not isinstance(block, dict):
            continue
        for country_key in _country_keys():
            entries = block.get(country_key) or []
            if isinstance(entries, dict):
                entries = [entries]
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                for typo, canonical in _LOCALIZED_DOSE_KEY_TYPOS.items():
                    if typo in entry:
                        offenders.append(
                            f"  drugs.{block_name}.{country_key}: drug={entry.get('drug_name', '')!r} "
                            f"has key {typo!r} — did you mean {canonical!r}? "
                            f"(Issue #476 localized dose instruction key)"
                        )
    if offenders:
        raise ValueError(
            f"disease {disease_id!r}: localized dose instruction key typo(s) detected "
            f"(silent-drop risk — the reader would swallow the typo and emit no text):\n" + "\n".join(offenders)
        )


# ---------------------------------------------------------------------------
# Narrative spec models (Tier 1 #3 α-min-1 Task 4)
# ---------------------------------------------------------------------------


class PhysicalExamSystemFindings(BaseModel):
    """Severity-stratified physical exam findings for a single organ system.

    Use ``all`` for severity-agnostic findings (e.g. "整、心雑音なし").
    Use ``mild`` / ``moderate`` / ``severe`` for severity-specific wording.
    """

    model_config = ConfigDict(extra="forbid")

    mild: str = ""
    moderate: str = ""
    severe: str = ""
    all: str | None = None  # severity-agnostic override


class PhysicalExamDayFindings(BaseModel):
    """Physical exam findings for a single clinical day grouped by organ system."""

    model_config = ConfigDict(extra="forbid")

    general: PhysicalExamSystemFindings = Field(default_factory=PhysicalExamSystemFindings)
    cardiovascular: PhysicalExamSystemFindings = Field(default_factory=PhysicalExamSystemFindings)
    respiratory: PhysicalExamSystemFindings = Field(default_factory=PhysicalExamSystemFindings)
    abdominal: str = ""
    neurological: str = ""
    # Mental status examination (Issue #2132), severity-specific like general.
    psychiatric: PhysicalExamSystemFindings = Field(default_factory=PhysicalExamSystemFindings)


class HpiTemplate(BaseModel):
    """HPI (history of present illness) template parameters."""

    model_config = ConfigDict(extra="forbid")

    # How the illness begins (Issue #3228): ``injury`` (an injury today),
    # ``acute`` (abrupt, hours), ``subacute`` (days), ``gradual`` (weeks) or
    # ``elective`` (planned admission). Selects the generic onset sentence
    # ``narrative_phrases.yaml::hpi.onset_by_type`` when ``onset_pattern`` has
    # no authored text, so the onset agrees with the mechanism.
    onset_type: Literal["injury", "acute", "subacute", "gradual", "elective"] | None = None
    onset_pattern: dict[str, str] = Field(default_factory=dict)  # mild/moderate/severe → text
    # Sentence clauses (without the final 。); the first is written after the
    # onset sentence. Never an onset adjective such as 急性発症 (use onset_type).
    trigger_options: list[str] = Field(default_factory=list)


class DischargeInstructions(BaseModel):
    """Discharge instruction texts keyed by language (``en`` / ``ja``)."""

    model_config = ConfigDict(extra="forbid")

    follow_up: dict[str, str] = Field(default_factory=dict)
    activity: dict[str, str] = Field(default_factory=dict)
    medications: dict[str, str] = Field(default_factory=dict)
    emergency: dict[str, str] = Field(default_factory=dict)
    diet_lifestyle: dict[str, str] = Field(default_factory=dict)


class NarrativeSpec(BaseModel):
    """Top-level narrative specification stored under ``DiseaseProtocol.narrative``.

    Consumed by TemplateNarrativeGenerator (Task 6) to produce per-disease
    clinical narratives rather than generic boilerplate.
    ``physical_exam_findings`` maps:  archetype_name → day_str → PhysicalExamDayFindings

    v9 (2026-08-17): added ``outpatient_soap_template`` for chronic-disease
    follow-up encounters. Complements the existing encounter-side template
    (populated on ~17 encounter YAMLs covering screening / vaccination /
    referral). Density audit found 132/375 v10 outpatient encounters were
    "血圧管理・処方薬の見直し" style chronic follow-ups matching NO
    encounter YAML — they now route through the disease-side template
    when their primary chronic condition maps to a disease with this
    field populated. Uses the same OutpatientSoapTemplate shape as
    encounter side so the routing chain (encounter → disease → engine
    fallback) can consume either uniformly.
    """

    model_config = ConfigDict(extra="forbid")

    hpi_template: HpiTemplate = Field(default_factory=HpiTemplate)
    physical_exam_findings: dict[str, dict[str, PhysicalExamDayFindings]] = Field(default_factory=dict)
    discharge_instructions: DischargeInstructions = Field(default_factory=DischargeInstructions)
    outpatient_soap_template: Any | None = None  # OutpatientSoapTemplate shape (deferred import to avoid cycle)


class DailyTrajectoryEntry(BaseModel):
    """SOAP-structured clinical note entry for a single inpatient day."""

    model_config = ConfigDict(extra="forbid")

    subjective: str = ""
    objective: str = ""
    assessment: str = ""
    plan: str = ""


class ImagingOrderSpec(BaseModel):
    """Imaging order entry inside DiseaseProtocol (Tier 1 #2 PR1).

    One entry = one imaging study ordered at a specific day in the admission.
    The imaging enricher (Task 4) uses ``abnormal_rate_by_severity`` to sample
    whether the study is normal or abnormal and pick an impression template.
    """

    model_config = ConfigDict(extra="forbid")

    modality: str
    body_site: str
    views: list[str] = Field(default_factory=list)
    urgency: str = "routine"
    # Issue #3024: the order reason as a language map ({en, ja}); a plain
    # string is the English text. ServiceRequest.reasonCode.text reads it.
    clinical_indication: str | dict[str, str] = ""
    day: int = 0
    contrast: bool = False
    only_if_severity: list[str] = Field(default_factory=list)
    abnormal_rate_by_severity: dict[str, float] = Field(default_factory=dict)


class RateBand(BaseModel):
    """A per-encounter rate (beats/min): normal around ``mean`` with ``sd``,
    clipped to ``[min, max]``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    mean: float
    sd: float = Field(ge=0)
    min: float
    max: float

    @model_validator(mode="after")
    def _ordered(self) -> RateBand:
        if not self.min <= self.mean <= self.max:
            raise ValueError(f"rate band needs min <= mean <= max, got {self.min} / {self.mean} / {self.max}")
        return self


class HoursToControl(BaseModel):
    """Hours from the first rate-control dose to the controlled rate, by
    course archetype (``default`` for an archetype not listed)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    default: float = Field(gt=0)
    by_archetype: dict[str, float] = Field(default_factory=dict)


class VentricularRateSpec(BaseModel):
    """``ventricular_rate`` of an arrhythmia protocol (Issue #3274): the
    ventricular rate the heart rate follows during the stay. Before the first
    given dose of a ``rate_control_classes`` drug it is the presenting rate of
    the severity; it then falls linearly to the controlled rate over the
    archetype's ``hours_to_control``. The stay is held until the rate is below
    ``discharge_below_bpm``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    rate_control_classes: tuple[str, ...] = Field(min_length=1)
    presenting_bpm: dict[str, RateBand] = Field(min_length=1)
    controlled_bpm: RateBand
    hours_to_control: HoursToControl
    # The stay is not discharged (and is extended up to the maximum LOS)
    # while the ventricular rate is at or above this rate.
    discharge_below_bpm: float = Field(gt=0)
    source: str = Field(min_length=1)

    @model_validator(mode="after")
    def _catalog_classes(self) -> VentricularRateSpec:
        from clinosim.codes.drugs import all_drug_ids, drug_classes

        known = {c for d in all_drug_ids() for c in drug_classes(d)}
        unknown = sorted(set(self.rate_control_classes) - known)
        if unknown:
            raise ValueError(f"ventricular_rate.rate_control_classes {unknown} are not classes of any catalog drug")
        if self.controlled_bpm.max >= self.discharge_below_bpm:
            raise ValueError("ventricular_rate.controlled_bpm.max must be below discharge_below_bpm")
        return self

    def hours_to_control_for(self, archetype: str) -> float:
        """Hours to the controlled rate for the course ``archetype``."""
        return float(self.hours_to_control.by_archetype.get(archetype, self.hours_to_control.default))


class AntithromboticCountryPlan(BaseModel):
    """One country's timing of the antithrombotic plan (days of the stay,
    day 0 = the admission day)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    antiplatelet_start_day: int = Field(ge=0)
    dapt_start_day: int = Field(ge=0)
    anticoagulant_start_day: dict[str, int] = Field(min_length=1)


class AntithromboticPlanSpec(BaseModel):
    """``antithrombotic_plan`` of a protocol (Issue #3277): which of the
    ``drugs`` blocks hold the antiplatelet and anticoagulant agents, who is
    anticoagulated instead of given an antiplatelet, and the in-stay start
    days by country (read by ``simulator.antithrombotic_plan``)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    antiplatelet_block: str = Field(min_length=1)
    anticoagulant_block: str = Field(min_length=1)
    # ICD-10 codes (prefix match) of the chronic conditions that indicate an
    # oral anticoagulant (atrial fibrillation).
    oac_indication_codes: tuple[str, ...] = Field(min_length=1)
    # Severities of a minor stroke, given short-term dual antiplatelet therapy.
    dapt_severities: tuple[str, ...] = ()
    dapt_days: int = Field(gt=0)
    by_country: dict[str, AntithromboticCountryPlan] = Field(min_length=1)


class PreoperativeResultReuse(BaseModel):
    """Which results of the pre-operative visit an elective admission reuses instead of ordering them again."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    # A result older than this many days on the admission day is ordered again.
    valid_days: int = Field(gt=0)
    # Admission test name -> the name the pre-operative visit orders it under.
    tests: dict[str, str] = Field(min_length=1)
    source: str = Field(min_length=1)


class DiseaseProtocol(BaseModel):
    """Loaded disease protocol from YAML. Validated by Pydantic."""

    # Author-time defense against the C1 silent-drop class (FP-YAML-3): an unrecognized
    # top-level YAML key (typo or unwired field) raises at load instead of being dropped.
    model_config = ConfigDict(extra="forbid")

    disease_id: str
    icd_codes: dict[str, Any]
    # Issue #4483: no ``incidence`` block — the population module reads the
    # incidence, seasonal curve and risk multipliers of a disease from
    # ``locale/<cc>/demographics.yaml`` only.
    severity: dict[str, Any]
    course_archetypes: dict[str, Any] = {}
    # Per-disease patient-risk-factor adjustments to archetype selection probabilities
    # (FP-YAML-2b). Consumed by sample_archetype via _apply_archetype_modifiers.
    archetype_modifiers: list[dict[str, Any]] = []
    initial_state_impact: dict[str, dict[str, float]] = {}
    diagnostic: dict[str, Any] = {}
    order_protocols: dict[str, Any] = {}
    target_los: dict[str, Any] = {}
    complications: list[dict[str, Any]] = []
    # Issue #2291: the disease-id → ICD relations held by the disease YAML.
    implied_chronic_codes: list[str] = []
    sequela_code: str | None = None
    likelihood_ratios: dict[str, Any] = {}
    # ``admission``: the names of the key admission labs (Issue #4483), read by
    # the progress note's lab course and by the admission-lab fallback of
    # ``order.engine.place_admission_orders``. Their expected distributions are
    # under ``planned.expected_lab_distributions``.
    expected_lab_distributions: dict[str, Any] = {}
    drugs: dict[str, Any] = {}
    # NOTE: reference_ranges was removed — it duplicated the live
    # locale-side lab reference ranges (locale is the single source; AD-30).
    # Issue #4483: the unread blocks presenting_symptoms, drug_interactions
    # (seed of a planned FHIR DetectedIssue resource) and
    # expected_vital_distributions (calibration targets) are kept under
    # ``planned:``.
    # Per country, only ``in_hospital_mortality`` and ``thirty_day_readmission``
    # (read by the simulator); the other benchmark targets are under
    # ``planned.outcome_benchmarks`` (Issue #4483).
    outcome_benchmarks: dict[str, Any] = {}
    # Issue #4764: the least urgent ED triage level of the presentation (1-5); read by modules/triage.
    max_triage_level: int | None = Field(default=None, ge=1, le=5)
    # Issue #3274: the ventricular rate of an arrhythmia presentation (AF
    # with rapid ventricular response), read by observation.ventricular_rate.
    ventricular_rate: VentricularRateSpec | None = None
    # Issue #3277: in-stay and discharge antithrombotic regimen of a stroke.
    antithrombotic_plan: AntithromboticPlanSpec | None = None

    # Disease metadata (eliminates hardcoding in simulator)
    chief_complaint: str | dict[str, str] = ""  # str or {en: "...", ja: "..."}
    department: str = "internal_medicine"
    encounter_type: str = "medical"  # "medical" | "surgical" | "trauma"
    requires_surgery: bool = False
    minimum_severity: str | None = None  # force minimum severity (e.g. "moderate" for fracture)
    # Issue #2132: False keeps the patient to the sampled LOS instead of
    # discharging once the physiology meets the generic criteria — for
    # admissions whose recovery (mood, suicidal ideation) is not a
    # physiological state.
    state_based_discharge: bool = True
    readmission_eligible: bool = True  # False for surgical conditions like fractures
    # "elective" = scheduled admission (admit source outp, priority EL, no ED
    # companion); "emergency" = admitted through the ED (default).
    admission_route: Literal["emergency", "elective"] = "emergency"
    # Issue #4701: admission orders the pre-operative visit already resulted.
    preoperative_result_reuse: PreoperativeResultReuse | None = None
    procedure: dict[str, Any] = {}  # Surgical procedure details (approach, duration, etc.)
    # Issue #3258: per-country weighted external-cause codes of an injury admission
    # ({country_slot: [{code, weight}]}); a country without a list records none.
    external_cause: dict[str, list[dict[str, Any]]] = {}
    # Issue #3258: weighted secondary diagnosis codes of the stay (one is drawn
    # per stay), e.g. the extent of a burn (T31.x).
    secondary_diagnosis: list[dict[str, Any]] = []
    medication_holds: list[dict[str, Any]] = []  # Home medications to hold during this admission
    # Issue #3234: an acute coronary syndrome. A patient on an oral
    # anticoagulant gets the in-stay antiplatelets of the drug_safety
    # ``triple_therapy_after_acs`` plan (the one the discharge Rx applies).
    acs_antithrombotic_plan: bool = False
    # Acute coronary syndrome → primary myocardial necrosis (drives high troponin/CK-MB,
    # vs the mild type-2 elevation any cardiac dysfunction produces). AD-55.
    causes_myocardial_injury: bool = False
    # VTE-spectrum scenario flag (PE / DVT / embolic ischemic stroke): pushes
    # D-dimer into the clinically positive range. NOT for hemorrhagic_stroke
    # (intracerebral fibrinolysis is captured by coagulation_status alone),
    # and NOT for AF / sepsis / COPD that order D-dimer to screen for
    # complications — their D-dimer rises only via inflammation / DIC. Phase 2a.
    causes_vte: bool = False
    # Primary acid-base disturbance mechanism — routes the scenario's ph_status between the
    # metabolic (HCO3) and respiratory (pCO2) axes so blood gas + compensation are coherent
    # (e.g. DKA = metabolic → Kussmaul low pCO2; COPD = respiratory → compensatory high
    # HCO3). "metabolic" | "respiratory" | "mixed". AD-57.
    acid_base_type: str = "metabolic"
    # Chronic glycemic control implied by the scenario (1.0=excellent .. 0.0=very poor).
    # When set (e.g. DKA/HHS imply long-standing poor control), the inpatient simulator
    # overrides the patient's sampled glycemic_control for this admission so HbA1c is
    # coherently high even for new-onset diabetes (no prior E11 condition). AD-57.
    chronic_glycemic_control: float | None = None
    # Imaging orders (Tier 1 #2 PR1, AD-56): list of imaging studies to place at
    # specified admission days. Optional default = [] so existing disease YAMLs without
    # imaging_orders: remain valid (no-op safe Pydantic optional field).
    imaging_orders: list[ImagingOrderSpec] = Field(default_factory=list)
    # Narrative spec (Tier 1 #3 α-min-1 Task 4): hpi_template, physical_exam_findings,
    # discharge_instructions.  Optional default = None so existing disease YAMLs without
    # a narrative: block continue to validate without error.
    narrative: NarrativeSpec | None = None
    # Issue #4499: the clinical properties core code reads (disease/traits.py),
    # in place of disease-id sets in Python. Read as an attribute only, so it
    # is left out of ``model_dump()`` like ``planned``.
    traits: DiseaseTraits = Field(default_factory=DiseaseTraits, exclude=True)
    # Issue #4482: authored data for behavior that is intended but not yet
    # modelled, at the path it will have once modelled (configuration spec §2).
    # Accepted and reported (``clinosim.datafiles.planned_keys``), never read by
    # generation, and left out of ``model_dump()``.
    planned: dict[str, Any] = Field(default_factory=dict, exclude=True)

    @model_validator(mode="after")
    def _course_archetypes_and_modifiers_are_wired(self) -> DiseaseProtocol:
        """Trajectory keys are trajectory-able state vars, and every archetype
        modifier names a known condition and an archetype the disease defines
        (the six fallback archetypes when it defines none) — otherwise they
        would silently no-op (FP-DELTA-VALIDATE / FP-YAML-2b)."""
        from clinosim.modules.clinical_course.engine import (
            FALLBACK_PROBABILITIES,
            validate_archetype_modifiers,
            validate_course_archetypes,
        )

        arch_names = set(self.course_archetypes) or set(FALLBACK_PROBABILITIES)
        validate_archetype_modifiers(self.disease_id, self.archetype_modifiers, arch_names)
        validate_course_archetypes(self.disease_id, self.course_archetypes)
        if self.ventricular_rate is not None:
            unknown = sorted(set(self.ventricular_rate.hours_to_control.by_archetype) - arch_names)
            missing = sorted(
                set((self.severity or {}).get("distribution") or {}) - set(self.ventricular_rate.presenting_bpm)
            )
            if unknown or missing:
                raise ValueError(
                    f"{self.disease_id}: ventricular_rate names unknown archetypes {unknown} "
                    f"or lacks presenting_bpm for severities {missing}"
                )
        # Issue #4493: the shape of every archetype, day step and modifier
        # (unknown keys, start blocks keyed by a country slot or ``all``,
        # complication_treatment and stop_action blocks).
        validate_course_archetype_blocks(self.disease_id, self.course_archetypes, self.archetype_modifiers)
        if self.antithrombotic_plan is not None:
            _validate_antithrombotic_plan(self.disease_id, self.antithrombotic_plan, self.drugs, self.severity)
        return self


def _validate_antithrombotic_plan(
    disease_id: str, plan: AntithromboticPlanSpec, drugs: dict[str, Any], severity: dict[str, Any]
) -> None:
    """The plan names drug blocks that exist for every country it covers, gives
    every severity of the disease an anticoagulant start day, and names real
    severities (a typo would silently never match)."""
    severities = set((severity or {}).get("distribution") or {})
    for block_name in (plan.antiplatelet_block, plan.anticoagulant_block):
        block = drugs.get(block_name)
        if not isinstance(block, dict):
            raise ValueError(f"{disease_id}: antithrombotic_plan names drugs.{block_name}, which is not a drug block")
        missing = sorted(set(plan.by_country) - set(block))
        if missing:
            raise ValueError(f"{disease_id}: drugs.{block_name} lacks entries for {missing}")
    unknown = sorted(set(plan.dapt_severities) - severities)
    if unknown:
        raise ValueError(f"{disease_id}: antithrombotic_plan.dapt_severities {unknown} are not severities")
    for country, country_plan in plan.by_country.items():
        absent = sorted(severities - set(country_plan.anticoagulant_start_day))
        if absent:
            raise ValueError(f"{disease_id}: antithrombotic_plan.{country} lacks anticoagulant_start_day for {absent}")


@lru_cache(maxsize=64)
def load_disease_protocol(disease_id: str) -> DiseaseProtocol:
    """Load a disease protocol YAML and validate.

    Cached (maxsize=64 covers the ~32 diseases with margin). The returned
    ``DiseaseProtocol`` is a SHARED instance — callers MUST treat it as
    read-only (Pydantic models are mutable by default, but no call site mutates
    the loaded protocol; verified by grep during the loader-commonization
    refactor). Called per scenario in the simulation hot path.
    """
    filename = f"{disease_id}.yaml"
    protocol_path = _REF_DIR / filename
    if not protocol_path.exists():
        raise FileNotFoundError(f"disease protocol not found: {protocol_path}")

    # Issue #3265: an order or prescription states one dose, so every dose
    # range the protocol writes is resolved to one dose here (the written
    # range stays on the entry as ``titration_range``). On a copy: the parsed
    # YAML is shared.
    from copy import deepcopy

    from clinosim.modules.order.dose_range import resolve_protocol_dose_ranges

    data = resolve_protocol_dose_ranges(deepcopy(load_data_yaml(protocol_path)))

    # Issue #4499: an unknown or mistyped trait names the file and the key.
    validate_traits(data, source=filename)
    try:
        protocol = DiseaseProtocol(**data)
    except ValidationError as exc:
        # Issue #4807: the model error names the key; name the file to fix as well.
        raise ValueError(f"{protocol_path}: {exc}") from exc
    # Fail-loud severity-block validation (FP-SEV-MODEL). Imported here to avoid a
    # module-import cycle (severity.py has no dependency on protocol.py).
    from clinosim.modules.disease.severity import _validate_severity_block

    _validate_severity_block(disease_id, data.get("severity", {}), protocol.minimum_severity)

    from clinosim.modules.clinical_course.complication_entry import validate_complication_entries
    from clinosim.modules.clinical_course.engine import validate_complication_risk_factors

    # Fail-loud shape of every complication block (Issue #4138): unknown keys and
    # wrong types, nested mappings included. Validation only — the protocol keeps
    # the blocks as written (key order drives the RNG draw order).
    validate_complication_entries(disease_id, data.get("complications") or [], source=filename)

    # Fail-loud complication risk-factor vocabulary (Issue #2093). The
    # course_archetypes / archetype_modifiers checks run in the model.
    validate_complication_risk_factors(disease_id, data.get("complications") or [])

    # Fail-loud initial_state_impact + complications state-var validation
    # (FP-DELTA-VALIDATE). Sibling of anion_gap_status silent-drop
    # closed in — catches typo'd or unmodeled state-var keys that
    # would silently no-op in apply_state_delta at both delta sinks.
    from clinosim.modules.physiology.engine import (
        validate_complications_state_impact,
        validate_initial_state_impact,
    )

    validate_initial_state_impact(disease_id, data.get("initial_state_impact", {}) or {})
    validate_complications_state_impact(disease_id, data.get("complications", []) or [])

    # Fail-loud drug-block route fallback validation (Issue #455). Catches entries
    # whose dose string names a route that excludes the fallback the reader would
    # substitute — the class PR #457 missed because its sweep keyed on drug names
    # rather than dose strings.
    _validate_drug_route_consistency(disease_id, data.get("drugs", {}) or {})

    # Fail-loud drug-block duration_days fallback validation (Issue #462).
    # Sibling to the route-fallback check: entries whose dose names an
    # administration interval longer than one week (`weekly`, `q6months` etc.)
    # must declare `duration_days` explicitly, so the reader does not substitute
    # a 7-day supply that contradicts the dose.
    _validate_drug_block_duration_days(disease_id, data.get("drugs", {}) or {})

    # Fail-loud localized dose instruction key typo defense (Issue #476).
    # Catches likely typos of `dose_ja` / `dose_en` (`dose_jp`, `dose_us`, etc.)
    # that would otherwise silently swallow the authored instruction.
    _validate_drug_entry_localized_dose_keys(disease_id, data.get("drugs", {}) or {})
    _validate_discharge_dose_schema(disease_id, data.get("drugs", {}) or {})

    # Issue #460: drugs.escalation type-signal validation (Layer 1).
    # Layer 2/3 (legacy marker reject + type/route co-occurrence) are wired in a
    # follow-up commit after the 3 shipped YAMLs are migrated (Task 5).
    _validate_escalation_type_signal(disease_id, data.get("drugs", {}) or {})
    validate_first_line_select(disease_id, data.get("drugs", {}) or {})
    validate_first_line_step_down(disease_id, data.get("drugs", {}) or {})
    validate_first_line_schedule(disease_id, data.get("drugs", {}) or {})
    _validate_no_name_only_drug(disease_id, data)
    _validate_supportive_drug_identity(disease_id, data.get("order_protocols", {}) or {})

    # Issue #458: import-time route vocabulary validation. Walks every `route:`
    # value in the whole YAML (not only `drugs`) so newly-added blocks are
    # covered without maintenance here.
    _validate_drug_route_vocabulary(disease_id, data)
    _validate_no_inline_jp_drug_codes(disease_id, data)

    # Fail-loud shape of the nested protocol blocks (design section 6.5): an
    # unknown key or a wrong type at any depth names the file and the key path.
    # Validation only — the protocol keeps the blocks as written. Last, so a
    # block an earlier check rejects keeps that check's message.
    validate_blocks(disease_id, data, source=filename)
    return protocol


@cache
def load_all_disease_protocols() -> dict[str, DiseaseProtocol]:
    """Auto-discover and load all disease protocol YAMLs in this package. Cached.

    Globs ``_REF_DIR`` (this module's own ``reference_data/``) in sorted order
    and delegates each file to ``load_disease_protocol``. No silent skip: an
    invalid YAML raises loudly (silent-no-op defense, PR-A lesson). Canonical
    home for the aggregate loader that used to live cross-package in
    ``simulator/helpers.py``.
    """
    protocols: dict[str, DiseaseProtocol] = {}
    for yaml_file in sorted(_REF_DIR.glob("*.yaml")):
        disease_id = yaml_file.stem
        protocols[disease_id] = load_disease_protocol(disease_id)
    return protocols


# ---------------------------------------------------------------------------
# Alternative-drug lookup for drug_safety.suggest_alternative (Issue #437 revive).
# ---------------------------------------------------------------------------


def alternatives_by_indication(
    protocol: DiseaseProtocol,
    indication_tag: str,
    country: str,
) -> list[dict[str, Any]]:
    """Return the list of alternative drug entries whose ``_indication_tag`` matches.

    Walks ``protocol.drugs`` (a dict of blocks such as ``alternative_penicillin_allergy``,
    ``mrsa_coverage``, ``hyperkalemia_management``), filters by
    ``_indication_tag == indication_tag``, and returns the country's list.
    The country (``US`` / ``JP``, or the legacy ``japan``) is mapped to the
    disease-YAML slot by ``countries.country_slot(..., scheme="legacy_japan")``
    (``us`` / ``japan``); a country without a profile raises ``KeyError``.
    Returns ``[]`` when no block matches.

    Wired by ``clinosim.modules.drug_safety.engine.suggest_alternative``.
    Closes Issue #437 dead-data class by giving these blocks a runtime reader.
    """
    from clinosim.countries import country_slot

    drugs = getattr(protocol, "drugs", None) or {}
    # Issue #4495: the disease-YAML slot of the country (``japan`` / ``us``);
    # the drug-block model admits no other country key.
    slot = country_slot(country, scheme="legacy_japan")
    out: list[dict[str, Any]] = []
    for _block_name, block in drugs.items():
        if not isinstance(block, dict):
            continue
        if block.get("_indication_tag") != indication_tag:
            continue
        country_entries: Any = block.get(slot, []) or []
        if isinstance(country_entries, dict):
            country_entries = [country_entries]
        out.extend(country_entries)
    return out


def working_diagnosis_code(value: str) -> str:
    """ICD-10 code of a ``working_diagnoses[].disease_id`` (Issue #3028).

    Pregnancy complications and lab-derived diagnoses store an ICD code there;
    an in-hospital new disease (``simulator/_dispatch.py``) stores its disease
    id, which resolves to that protocol's primary ICD code. Anything else is
    ``""`` — a disease key is never emitted as an ICD code. Shared by the FHIR
    secondary Condition and the death summary (Issue #3256)."""
    if is_icd10_shaped(value):
        return value
    protocol = load_all_disease_protocols().get(value)
    primary = str((protocol.icd_codes or {}).get("primary") or "") if protocol is not None else ""
    return primary if is_icd10_shaped(primary) else ""
