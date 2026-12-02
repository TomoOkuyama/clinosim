"""Disease protocol loader and data structures."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clinosim.codes.icd10 import is_icd10_shaped
from clinosim.datafiles import load_data_yaml
from clinosim.types.patient import ResumeWhen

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
# tests/unit/test_discharge_oral_route_integrity.py negative cases.
_ROUTE_DOSE_RE = re.compile(r"\b(" + "|".join(ROUTE_DOSE_TOKENS) + r")\b", re.IGNORECASE)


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
                f"disease {disease_id!r}: drug entry {node.get('drug', '')!r} carries code_yj; "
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
    for country_key in ("japan", "us"):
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
                    f"  drugs.discharge_oral.{country_key}: drug={entry.get('drug', '')!r} "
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
        for country_key in ("japan", "us"):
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
                        f"  drugs.{block_name}.{country_key}: drug={entry.get('drug', '')!r} "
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
_ALLOWED_ESCALATION_TYPES: frozenset[str] = frozenset({"medication", "procedure"})

# Issue #3274: ``drugs.first_line.select`` says how the entries are given.
# ``all`` (the default): every entry is ordered. ``one_of``: the entries are
# alternatives in order of preference; the drug-safety gate gives the first
# one that passes (``order.engine.first_line_alternative_groups``).
FIRST_LINE_SELECT_ALL = "all"
FIRST_LINE_SELECT_ONE_OF = "one_of"
_FIRST_LINE_SELECTS: frozenset[str] = frozenset({FIRST_LINE_SELECT_ALL, FIRST_LINE_SELECT_ONE_OF})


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


def validate_first_line_step_down(disease_id: str, drugs: dict[str, Any]) -> None:
    """Fail loudly on a ``drugs.first_line`` entry whose ``step_down`` (Issue
    #4113) names no oral ``drugs.discharge_oral`` entry with ``duration_days``
    of its country, or that states no ``duration_days`` of its own (the
    switch follows the stated end of the course)."""
    from clinosim.modules.order.step_down import step_down_entry

    block = drugs.get("first_line") if isinstance(drugs, dict) else None
    if not isinstance(block, dict):
        return
    for country, entries in block.items():
        for entry in [entries] if isinstance(entries, dict) else entries if isinstance(entries, list) else []:
            if not isinstance(entry, dict) or not entry.get("step_down"):
                continue
            where = f"disease {disease_id!r}: drugs.first_line.{country} {entry.get('drug_id')!r}"
            if not entry.get("duration_days"):
                raise ValueError(f"{where}: a step_down follows a course with duration_days")
            oral = step_down_entry(drugs, country, str(entry["step_down"]))
            if oral is None or str(oral.get("route", "PO")).upper() != "PO" or not oral.get("duration_days"):
                raise ValueError(
                    f"{where}: step_down {entry['step_down']!r} names no oral discharge_oral entry "
                    "with duration_days of the country"
                )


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
            drug_label = entry.get("drug") or entry.get("procedure", "")
            type_signal = entry.get("type")

            # Layer 1
            if type_signal is not None and type_signal not in _ALLOWED_ESCALATION_TYPES:
                raise ValueError(
                    f"drugs.escalation entry in disease {disease_id!r} has invalid "
                    f"type={type_signal!r} (country {country_key!r}, drug "
                    f"{drug_label!r}). Allowed: {sorted(_ALLOWED_ESCALATION_TYPES)}."
                )

            # Layer 2
            code_rxnorm = entry.get("code_rxnorm", "")
            if code_rxnorm in ("procedure", "N/A"):
                raise ValueError(
                    f"drugs.escalation entry in disease {disease_id!r} carries a "
                    f"legacy non-code marker (code_rxnorm={code_rxnorm!r}) at country {country_key!r}, "
                    f'drug {drug_label!r}. Migrate to `type: "procedure"` and '
                    f"remove the marker (Issue #460)."
                )

            # Layer 3
            if type_signal == "procedure" and entry.get("route"):
                raise ValueError(
                    f"drugs.escalation entry in disease {disease_id!r} with "
                    f'type="procedure" must not carry a `route` field '
                    f"(Procedure resource has no route). Remove `route` from entry "
                    f"at country {country_key!r}, drug {drug_label!r}."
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
        name = node.get("drug")
        if isinstance(name, str) and not node.get("drug_id") and name not in _NAME_ONLY_DRUG_EXEMPT:
            raise ValueError(
                f"disease {disease_id!r}: protocol entry {path or '<root>'} names drug {name!r} without a "
                "drug_id. Use `drug_id` (add the drug to codes/data/drugs.yaml if missing), or "
                "`procedure:` / `blood_product:` for a non-drug item."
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
    an ``IV_fluid`` line's must be an electrolyte solution.
    """
    from clinosim.codes.drugs import drug_classes, get_drug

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
                        "from the detail text (Issue #4398)."
                    )
                if declared and get_drug(str(declared)) is None:
                    raise ValueError(
                        f"disease {disease_id!r}: {where} drug_id {declared!r} is not in the drug catalog."
                    )
                if item.get("type") == "IV_fluid" and "electrolyte_solution" not in drug_classes(str(declared)):
                    raise ValueError(
                        f"disease {disease_id!r}: {where} IV_fluid drug_id {declared!r} is not an electrolyte solution."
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
    for country_key in ("japan", "us"):
        entries = block.get(country_key) or []
        if isinstance(entries, dict):
            entries = [entries]
        for entry in entries if isinstance(entries, list) else []:
            if not isinstance(entry, dict):
                continue
            where = f"drugs.discharge_oral.{country_key}: drug={entry.get('drug_id') or entry.get('drug')!r}"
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
        for country_key in ("japan", "us"):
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
                            f"  drugs.{block_name}.{country_key}: drug={entry.get('drug', '')!r} "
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


class HoldResumeSpec(BaseModel):
    """``resume`` of a ``medication_holds`` entry (Issue #4288): a home drug
    the entry held at discharge is restarted at the first outpatient visit at
    least ``after_days`` after the first day of the stay, for a patient with a
    chronic condition of the ``indication`` group (``codes/data/valuesets.yaml``,
    a patient condition group). Read by
    ``disease.discharge_holds.resumption_due``.

    Issue #4350: a rule on renal recovery instead of a number of days, ``when``
    (``types.patient.ResumeWhen``): ``renal_recovered`` restarts the drug at a
    visit whose creatinine no longer meets the acute kidney injury definition
    against the stay's baseline (``renal.aki_response.renal_recovered``);
    ``never`` keeps it stopped. A rule is either ``after_days`` with
    ``indication`` or ``when``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    after_days: int | None = Field(default=None, gt=0)
    indication: str | None = Field(default=None, min_length=1)
    when: ResumeWhen | None = None

    @model_validator(mode="after")
    def _indication_is_a_patient_condition_group(self) -> HoldResumeSpec:
        from clinosim.codes.valuesets import patient_condition_names

        if self.indication is not None and self.indication not in patient_condition_names():
            raise ValueError(f"resume.indication {self.indication!r} is not a patient condition group")
        return self

    @model_validator(mode="after")
    def _one_kind_of_rule(self) -> HoldResumeSpec:
        timed = self.after_days is not None and self.indication is not None
        partial = (self.after_days is None) != (self.indication is None)
        if partial or timed == (self.when is not None):
            raise ValueError("a resume rule is either after_days with indication, or when")
        return self


class MedicationHoldSpec(BaseModel):
    """One ``medication_holds`` entry of a protocol: the drugs held on
    admission (and at discharge with ``applies_at_discharge``), the reason,
    and, for a discharge hold, an optional ``resume`` rule (Issue #4288). The
    protocol keeps the entries as the plain dicts its readers use; each one is
    validated against this model at load."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    drugs: list[str] = Field(min_length=1)
    reason: str = Field(min_length=1)
    applies_at_discharge: bool = False
    resume: HoldResumeSpec | None = None

    @model_validator(mode="after")
    def _resume_needs_a_discharge_hold(self) -> MedicationHoldSpec:
        if self.resume is not None and not self.applies_at_discharge:
            raise ValueError("a medication hold with a resume rule must apply at discharge")
        return self


class DiseaseProtocol(BaseModel):
    """Loaded disease protocol from YAML. Validated by Pydantic."""

    # Author-time defense against the C1 silent-drop class (FP-YAML-3): an unrecognized
    # top-level YAML key (typo or unwired field) raises at load instead of being dropped.
    model_config = ConfigDict(extra="forbid")

    disease_id: str
    icd_codes: dict[str, Any]
    incidence: dict[str, Any]
    severity: dict[str, Any]
    presenting_symptoms: list[dict[str, Any]] = []
    course_archetypes: dict[str, Any] = {}
    # Per-disease patient-risk-factor adjustments to archetype selection probabilities
    # (FP-YAML-2b). Consumed by select_archetype via _apply_archetype_modifiers.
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
    expected_lab_distributions: dict[str, Any] = {}
    expected_vital_distributions: dict[str, Any] = {}
    drugs: dict[str, Any] = {}
    # NOTE: reference_ranges was removed — it duplicated the live
    # locale-side lab reference ranges (locale is the single source; AD-30). The
    # sibling authored-but-unwired blocks (drug_interactions below and
    # expected_vital_distributions at line 128) are RETAINED as future-wiring
    # seeds, not deleted: drug_interactions seeds the planned FHIR DetectedIssue
    # resource (docs/design-notes/2026-06-30-tier1-document-and-event-density-master-plan.md), and
    # expected_vital_distributions is a candidate target for the cohort-level
    # completeness audit axis (fix-point registry FP-COMPLETENESS-GATE).
    drug_interactions: list[dict[str, Any]] = []
    outcome_benchmarks: dict[str, Any] = {}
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
        _validate_treatment_start_keys(self.disease_id, self.course_archetypes)
        _validate_complication_treatments(self.disease_id, self.course_archetypes)
        _validate_archetype_stop_actions(self.disease_id, self.course_archetypes)
        if self.antithrombotic_plan is not None:
            _validate_antithrombotic_plan(self.disease_id, self.antithrombotic_plan, self.drugs, self.severity)
        return self

    @model_validator(mode="after")
    def _medication_holds_are_valid(self) -> DiseaseProtocol:
        """Every ``medication_holds`` entry is a :class:`MedicationHoldSpec`
        (an unknown key or a malformed ``resume`` rule raises at load, Issue
        #4288); the entries stay plain dicts for their readers."""
        for hold in self.medication_holds:
            MedicationHoldSpec.model_validate(hold)
        return self


ALL_COUNTRIES_KEY = "all"
"""Key of a ``treatment_modifications.day_N.start`` block whose entries apply
to every country (Issue #3325)."""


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


def _validate_treatment_start_keys(disease_id: str, course_archetypes: dict[str, Any]) -> None:
    """Every ``course_archetypes.<name>.treatment_modifications.day_N.start``
    is keyed by a country slot (``japan`` / ``us``) or ``all``; any other key
    would start nothing (Issue #3325: the sepsis shock starts sat under a key
    the daily loop did not read)."""
    from clinosim.countries import country_slot
    from clinosim.country_profile import supported_countries

    allowed = {ALL_COUNTRIES_KEY, *(country_slot(c, scheme="legacy_japan") for c in supported_countries())}
    offenders: list[str] = []
    for arch_name, arch in course_archetypes.items():
        mods = (arch or {}).get("treatment_modifications") if isinstance(arch, dict) else None
        for day, mod in (mods or {}).items():
            start = mod.get("start") if isinstance(mod, dict) else None
            if start is None:
                continue
            keys = set(start) if isinstance(start, dict) else {f"<{type(start).__name__}>"}
            offenders += [f"{arch_name}.{day}.start.{k}" for k in sorted(keys - allowed)]
    if offenders:
        raise ValueError(
            f"{disease_id}: treatment_modifications start blocks must be keyed by "
            f"{sorted(allowed)}; unread keys: {', '.join(offenders)}"
        )


def _validate_complication_treatments(disease_id: str, course_archetypes: dict[str, Any]) -> None:
    """Every ``course_archetypes.<name>.treatment_modifications.day_N.complication_treatment``
    (Issue #4302) names exactly a ``complication`` and a non-empty list of ``actions``; anything
    else would treat nothing. That each action is a treatment action the complication handlers
    execute (``complication_actions.yaml`` ``treatment_actions``) is checked by the daily loop
    when it runs one and by a guard test over every protocol."""
    offenders: list[str] = []
    for arch_name, arch in course_archetypes.items():
        mods = (arch or {}).get("treatment_modifications") if isinstance(arch, dict) else None
        for day, mod in (mods or {}).items():
            block = mod.get("complication_treatment") if isinstance(mod, dict) else None
            if block is None:
                continue
            actions = block.get("actions") if isinstance(block, dict) else None
            if (
                not isinstance(block, dict)
                or set(block) != {"complication", "actions"}
                or not isinstance(block["complication"], str)
                or not isinstance(actions, list)
                or not actions
                or not all(isinstance(a, str) for a in actions)
            ):
                offenders.append(f"{arch_name}.{day}.complication_treatment")
    if offenders:
        raise ValueError(
            f"{disease_id}: a complication_treatment block names exactly `complication` and a "
            f"non-empty `actions` list of treatment action keys; invalid: {', '.join(offenders)}"
        )


def _validate_archetype_stop_actions(disease_id: str, course_archetypes: dict[str, Any]) -> None:
    """Every ``course_archetypes.<name>.treatment_modifications.day_N.stop_action`` (Issue
    #4429) is a stop action key, a string, beside a non-empty ``stop`` list whose markers
    it names; without the list it would hold nothing. That the key is a stop action of the
    complication handlers (``complication_actions.yaml`` ``stop_actions``) is checked by the
    daily loop when it writes the markers and by a guard test over every protocol."""
    offenders: list[str] = []
    for arch_name, arch in course_archetypes.items():
        mods = (arch or {}).get("treatment_modifications") if isinstance(arch, dict) else None
        for day, mod in (mods or {}).items():
            if not isinstance(mod, dict) or "stop_action" not in mod:
                continue
            action, stop = mod["stop_action"], mod.get("stop")
            if not isinstance(action, str) or not action or not isinstance(stop, list) or not stop:
                offenders.append(f"{arch_name}.{day}.stop_action")
    if offenders:
        raise ValueError(
            f"{disease_id}: a stop_action names one stop action key beside a non-empty `stop` "
            f"list; invalid: {', '.join(offenders)}"
        )


def _validate_incidence_block(disease_id: str, incidence: dict[str, Any]) -> None:
    """Reject fields whose source of truth is the locale demographics (Issue #2288).

    The prerequisite chronic conditions of a disease are read from
    ``locale/<cc>/demographics.yaml`` ``disease_incidence``; a copy in the
    disease YAML was never read and had drifted from it.
    """
    if "prerequisite_condition" in incidence:
        raise ValueError(
            f"{disease_id}: incidence.prerequisite_condition belongs in "
            "locale/<cc>/demographics.yaml disease_incidence, not in the disease YAML"
        )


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
        raise FileNotFoundError(f"Disease protocol not found: {protocol_path}")

    # Issue #3265: an order or prescription states one dose, so every dose
    # range the protocol writes is resolved to one dose here (the written
    # range stays on the entry as ``titration_range``). On a copy: the parsed
    # YAML is shared.
    from copy import deepcopy

    from clinosim.modules.order.dose_range import resolve_protocol_dose_ranges

    data = resolve_protocol_dose_ranges(deepcopy(load_data_yaml(protocol_path)))

    protocol = DiseaseProtocol(**data)
    _validate_incidence_block(disease_id, data.get("incidence") or {})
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
    _validate_no_name_only_drug(disease_id, data)
    _validate_supportive_drug_identity(disease_id, data.get("order_protocols", {}) or {})

    # Issue #458: import-time route vocabulary validation. Walks every `route:`
    # value in the whole YAML (not only `drugs`) so newly-added blocks are
    # covered without maintenance here.
    _validate_drug_route_vocabulary(disease_id, data)
    _validate_no_inline_jp_drug_codes(disease_id, data)
    return protocol


@lru_cache(maxsize=1)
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


_COUNTRY_YAML_KEYS: dict[str, tuple[str, ...]] = {
    "us": ("us",),
    "jp": ("japan", "jp"),
    "japan": ("japan", "jp"),
}


def alternatives_by_indication(
    protocol: DiseaseProtocol,
    indication_tag: str,
    country: str,
) -> list[dict[str, Any]]:
    """Return the list of alternative drug entries whose ``_indication_tag`` matches.

    Walks ``protocol.drugs`` (a dict of blocks such as ``alternative_penicillin_allergy``,
    ``mrsa_coverage``, ``hyperkalemia_management``), filters by
    ``_indication_tag == indication_tag``, and returns the country's list.
    Handles the disease-YAML convention that country slots are named
    ``us`` / ``japan`` (full name), not the ISO-2 country code the caller uses.
    Returns ``[]`` when no match — never raises.

    Wired by ``clinosim.modules.drug_safety.engine.suggest_alternative``.
    Closes Issue #437 dead-data class by giving these blocks a runtime reader.
    """
    drugs = getattr(protocol, "drugs", None) or {}
    country_keys = _COUNTRY_YAML_KEYS.get(country.lower(), (country.lower(),))
    out: list[dict[str, Any]] = []
    for _block_name, block in drugs.items():
        if not isinstance(block, dict):
            continue
        if block.get("_indication_tag") != indication_tag:
            continue
        country_entries: Any = []
        for key in country_keys:
            country_entries = block.get(key, []) or []
            if country_entries:
                break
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
