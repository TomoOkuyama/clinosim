"""Lab-Observation code.coding[] strategy dispatch (JP-CLINS migration).

Migration chain (memo):

- **PR 1 (this file)** — introduce ``LabCodingKind`` enum + strategy
  protocol + 5 concrete strategies, refactor
  ``_fhir_observations._build_lab_observation`` to dispatch through
  ``select_lab_coding_strategy``. **byte-identical** guarantee: JP
  cohorts route to ``LegacyJSLMStrategy``, US cohorts to
  ``LegacyLOINCStrategy`` — both reproduce the pre-refactor inline
  emit exactly. No new coding kind is activated.
- **PR 2** — pkg installer + shared eCS SD loader (factors the axis
  runtime extractor). Enables the CoreLabo classification lookup.
- **PR 3** — implement ``CoreLaboStrategy`` real emit (memo
  §H.3 rev: 998-preferred code selection + material match + specimen
  back-derivation) + ``UncodedStrategy`` activation + LocalCode slice
  emit + display sanitization. Replaces the ``_classify_analyte``
  placeholder with real classification.
- **PR 4** — LOINC secondary retention decision on JP (JP Core parent
  binding is preferred, not required, so deletion is compliant).
- **PR 5** — CI invariant gate (axis 3 metrics == 100 %).

Enum stability
--------------
``LabCodingKind`` members are **fixed for the migration chain**.
Adding a new member is a breaking change to the dispatcher contract
and MUST come with a matching ``LabCodingStrategy`` implementation in
the same PR. This is why the enum is finalized in PR 1 rather than
extended incrementally — the placeholder dispatcher ships with all 5
targets and the classifier grows into them, so downstream call sites
never see an enum-widening event.

PR 1 invariant: ``emit_localcode_coding`` returns ``None``
-----------------------------------------------------------
Every strategy's ``emit_localcode_coding`` MUST return ``None`` in
PR 1. LocalCode slice emission is the byte-identical break point —
adding a LocalCode coding to any ``code.coding[]`` list would shift
downstream NDJSON hashes even if primary coding is unchanged. The
protocol carries the method so PR 3 can activate it without protocol
churn, but PR 1 relies on every strategy returning ``None`` here.
``tests/unit/output/test_lab_coding_strategy.py`` pins this per-strategy.

InfectionLabo policy
--------------------
``InfectionLaboStrategy.emit_codings`` **raises**
``NotImplementedError`` in PR 1..5. Returning an Uncoded coding as a
fallback would be a JP-CLINS spec violation (「感染症 5 項目該当なら
共有項目 JLAC code 必須」) and would silently look compliant. See
TODO ``T67-I1`` / ``T67-M1``. The classifier does not currently route
to this kind (production data emits 0 InfectionLabo-eligible
analytes), but if a call site ever selects this kind, failing loudly
is safer than emitting a wrong coding.
"""

from __future__ import annotations

import re
import unicodedata
from enum import StrEnum
from functools import cache
from typing import Any, Protocol

from clinosim.codes import code_exists, get_system_uri, system_key_for
from clinosim.codes import display as registry_display
from clinosim.codes import lookup as code_lookup
from clinosim.countries import lang_for
from clinosim.country_profile import country_profile, implementation, register_implementation, supported_countries
from clinosim.locale.loader import lab_display, load_code_mapping
from clinosim.modules.output.fhir_r4.labs.coding_package import LabCodeCandidate

# --------------------------------------------------------------------------- #
# JP-CLINS LocalCode display / code sanitization (memo 2026-07-26).
#
# JP-CLINS spec prose (not encoded as FHIR constraints, so no validator
# catches violations):
#   - LocalCode display: MUST NOT contain whitespace (half-width space,
#     full-width space, tabs); katakana MUST be full-width; alphanumeric
#     + symbols + space MUST be half-width; NO control characters.
#   - LocalCode code: alphanumeric + hyphen + underscore only (no other
#     symbols, no whitespace).
#   - code.text: whitespace is permitted (patient-facing text, not slice
#     match input); raw designation_ja goes here without sanitization.
#
# The sanitize helpers apply the display / code rules at emit time.
# Never applied to code.text — raw Japanese names go there so the
# display integrity is preserved (`動脈血 pH` → `code.text = "動脈血 pH"`
# + `display = "動脈血pH"`, both correct for their respective slots).


def uncoded_analyte_display(lab_name: str, lang: str) -> str:
    """Full name of an analyte with no standard code, for ``code.text`` and the
    JP-CLINS LocalCode display (shared lab display table, Issue #2267)."""
    return lab_display(lab_name, lang, style="formal")


def _sanitize_localcode_display(text: str) -> str:
    """Apply JP-CLINS LocalCode display rules to a Japanese analyte name.

    - Remove all whitespace (half-width space, full-width space \\u3000, tabs)
    - Normalize half-width katakana → full-width (NFKC form)
    - Strip C0/C1 control characters (Unicode category ``C*``)

    ``code.text`` MUST NOT be sanitized this way (whitespace permitted).
    """
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[\s　]+", "", text)
    text = "".join(c for c in text if not unicodedata.category(c).startswith("C"))
    return text


def _sanitize_localcode_code(name: str) -> str:
    """Apply JP-CLINS LocalCode code rules: alphanumeric + hyphen +
    underscore only. Anything else becomes underscore. Preserves the
    analyte's identifying shape while satisfying spec character-class
    restriction."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", name or "")


# --------------------------------------------------------------------------- #
# Kind enum — finalized in PR 1, extended only with matching strategy.


@cache
def _loinc_lab_country() -> str:
    """The country whose lab code mapping is the LOINC table: the first
    supported country whose profile codes labs in LOINC (Issue #3216)."""
    return next(c for c in supported_countries() if country_profile(c).code_system("lab") == "loinc")


def loinc_lab_code_mapping() -> dict[str, str]:
    """Canonical lab name → LOINC code (the lab code mapping of the country
    that codes labs in LOINC, ``code_mapping_lab.yaml``)."""
    return load_code_mapping("lab", _loinc_lab_country())


def lab_loinc(lab_name: str, order: dict) -> str:
    """The US LOINC of analyte ``lab_name`` as resulted in ``order`` (``""`` if none).

    Issue #2603: a panel may name the specimen-specific code of a component
    (``lab_panels.yaml`` ``component_loinc``; the bicarbonate of a blood gas
    is the arterial one, not the serum one the analyte maps to by default).
    """
    from clinosim.modules.order.panel_grouping import load_panel_definitions

    panel = load_panel_definitions().get(str(order.get("panel_key") or "")) or {}
    override = (panel.get("component_loinc") or {}).get(lab_name)
    if override:
        return str(override)
    return str(loinc_lab_code_mapping().get(lab_name) or "")


class LabCodingKind(StrEnum):
    """Which JP-CLINS lab coding strategy applies to a given
    (analyte, country) pair. See module docstring for stability policy."""

    CORELABO_JLAC10 = "corelabo_jlac10"
    INFECTION_LABO_JLAC10 = "infection_labo_jlac10"
    UNCODED = "uncoded"
    LEGACY_JSLM = "legacy_jslm"
    LEGACY_LOINC = "legacy_loinc"


# --------------------------------------------------------------------------- #
# Strategy protocol.


class LabCodingStrategy(Protocol):
    """Emits ``Observation.code.coding[]`` contents for a single lab
    result. Two hooks: ``emit_codings`` returns the primary (+ optional
    secondary) codings; ``emit_localcode_coding`` returns the LocalCode
    slice coding (or ``None`` in PR 1)."""

    kind: LabCodingKind

    def emit_codings(
        self,
        *,
        lab_name: str,
        order: dict,
        result: dict,
        country: str,
    ) -> list[dict]:
        """Return the primary + any secondary codings. Must be
        non-empty; caller uses ``codings[0]['code']`` as the primary
        code value for downstream profile-stack checks."""

    def emit_localcode_coding(
        self,
        *,
        lab_name: str,
        order: dict,
        result: dict,
        country: str,
    ) -> dict | None:
        """Return the LocalCode slice coding or ``None``.

        **PR 1 invariant**: every implementation MUST return ``None``.
        This is what makes the byte-identical guarantee hold across
        the strategy pattern refactor. PR 3 will introduce non-None
        returns from ``CoreLaboStrategy`` / ``UncodedStrategy`` /
        ``InfectionLaboStrategy``; ``LegacyJSLMStrategy`` /
        ``LegacyLOINCStrategy`` stay at ``None`` forever (they carry
        no LocalCode semantics)."""

    def localcode_text(
        self,
        *,
        lab_name: str,
        order: dict,
        result: dict,
        country: str,
    ) -> str | None:
        """The unsanitised name the LocalCode display is made from, or
        ``None`` when the strategy emits no LocalCode. ``code.text`` carries
        it as is: the whitespace the display rules strip stays in the text
        (Issue #4617)."""


# --------------------------------------------------------------------------- #
# Concrete strategies.


class LegacyJSLMStrategy:
    """JP pre-migration primary coding — reproduces the exact behavior
    of ``_build_lab_observation`` prior to PR 1 (JSLM generic OID
    primary + optional LOINC secondary). This is the byte-identical
    reference the strategy pattern refactor replaces the inline code
    with. It stays in the module after PR 3 as the default fallback
    for JP analytes that do not fit CoreLabo / InfectionLabo /
    Uncoded — analytes for which the pre-migration coding remains
    the most accurate available emit."""

    kind = LabCodingKind.LEGACY_JSLM

    def emit_codings(
        self,
        *,
        lab_name: str,
        order: dict,
        result: dict,
        country: str,
    ) -> list[dict]:
        """Return the lab codings from the country's JSLM (Japanese Society of Laboratory Medicine) code mapping,
        keyed by the
        analyte name."""
        code_map = load_code_mapping("lab", country)
        if lab_name in code_map:
            code_value = code_map[lab_name]
            code_system_key = system_key_for("lab", country)
        else:
            # Unmapped: fall back to the order_code under LOINC only when it
            # is a registered LOINC code — a canonical lab name ("SBP") under
            # the LOINC system would be a fabricated code (Issue #2300).
            order_code = str(order.get("order_code", "") or "")
            code_value = order_code if order_code and code_exists("loinc", order_code, exact=True) else ""
            code_system_key = "loinc"
        lang = lang_for(country)
        display_name = code_lookup(code_system_key, code_value, lang) if code_value else None
        if not display_name or display_name == code_value:
            display_name = lab_display(lab_name, lang, style="formal")
        # Issue #2138: an unmapped analyte without an order code has no primary
        # code — emit only the LOINC secondary instead of an empty-code coding.
        codings: list[dict] = []
        if code_value:
            codings.append({"system": get_system_uri(code_system_key), "code": code_value, "display": display_name})
        # JP dual coding: append LOINC secondary when a US-side mapping exists
        # and it differs from the primary code_value.
        loinc_code = lab_loinc(lab_name, order)
        if loinc_code and loinc_code != code_value:
            loinc_display = registry_display("loinc", loinc_code, "en") or lab_name
            codings.append(
                {
                    "system": get_system_uri("loinc"),
                    "code": loinc_code,
                    "display": loinc_display,
                }
            )
        return codings

    def emit_localcode_coding(self, **_kwargs: Any) -> dict | None:
        # PR 1 invariant + long-term policy: LegacyJSLM never emits
        # LocalCode. The eCS LocalCode slice is a CoreLabo-family
        # concept.
        return None

    def localcode_text(self, **_kwargs: Any) -> str | None:
        return None


class LegacyLOINCStrategy:
    """US primary coding — LOINC via ``code_mapping_lab.yaml``."""

    kind = LabCodingKind.LEGACY_LOINC

    def emit_codings(
        self,
        *,
        lab_name: str,
        order: dict,
        result: dict,
        country: str,
    ) -> list[dict]:
        """Return the LOINC coding of a lab result, or an empty list when the analyte has no LOINC code."""
        code_value = lab_loinc(lab_name, order)
        if code_value:
            code_system_key = system_key_for("lab", country)
        else:
            # Unmapped: the order_code goes under LOINC only when it is a
            # registered LOINC code, never an internal name (Issue #2584).
            order_code = str(order.get("order_code", "") or "")
            code_value = order_code if order_code and code_exists("loinc", order_code, exact=True) else ""
            code_system_key = "loinc"
        if not code_value:
            return []
        lang = lang_for(country)
        display_name = code_lookup(code_system_key, code_value, lang)
        if not display_name or display_name == code_value:
            display_name = lab_display(lab_name, lang, style="formal")
        return [
            {
                "system": get_system_uri(code_system_key),
                "code": code_value,
                "display": display_name,
            }
        ]

    def emit_localcode_coding(self, **_kwargs: Any) -> dict | None:
        # US path never emits LocalCode (eCS is JP-only).
        return None

    def localcode_text(self, **_kwargs: Any) -> str | None:
        return None


class UncodedStrategy:
    """JP-CLINS Uncoded slice — placeholder for PR 3 activation.

    Raises ``NotImplementedError`` in PR 1 because the classifier
    (``_classify_analyte``) does not route to this kind yet, so any
    call site reaching here would indicate an unexpected dispatcher
    path — better to fail loudly than to fabricate a coding."""

    kind = LabCodingKind.UNCODED

    def __init__(self) -> None:
        # Defensive fallback path — Uncoded emit relies on the JP-CLINS
        # pkg loader for the Uncoded slice constants; if pkg missing we
        # defer to LegacyJSLM rather than crash mid-generate.
        self._legacy = LegacyJSLMStrategy()

    def emit_codings(
        self,
        *,
        lab_name: str,
        order: dict,
        result: dict,
        country: str,
    ) -> list[dict]:
        """PR 3c real emit — JP-CLINS Uncoded slice for the 12 analytes
        classified UNCODED (blood gas / cardiac markers / metabolic +
        Glucose per T67-Glucose-disambig).

        Primary coding: ``(Uncoded CS URI, 99999999999999999,
        未標準化コード項目(JLAC))`` — spec-published constants. LOINC
        secondary is retained (mirrors LegacyJSLM / CoreLabo dual-coding
        for international interop; PR 4 will formalize retain ADR).
        """
        from clinosim.modules.output.fhir_r4.labs.coding_package import load_lab_coding_package

        pkg = load_lab_coding_package()
        if not pkg.is_available():
            # Defensive fallback — cohort still generates, just without
            # Uncoded emit (per T67-I1 rule this is safer than raising).
            return self._legacy.emit_codings(lab_name=lab_name, order=order, result=result, country=country)
        uncoded = pkg.uncoded_slice()
        primary: dict[str, Any] = {
            "system": uncoded.slice_system,
            "code": uncoded.codes[0].code,
            "display": uncoded.fixed_display,
        }
        codings: list[dict] = [primary]
        # LOINC secondary — Uncoded analytes typically do have a LOINC
        # code (they were classified Uncoded because CoreLabo lacks a
        # slice, not because LOINC is missing). Preserves interop.
        loinc_code = lab_loinc(lab_name, order)
        if loinc_code:
            loinc_display = registry_display("loinc", loinc_code, "en") or lab_name
            codings.append({"system": get_system_uri("loinc"), "code": loinc_code, "display": loinc_display})
        return codings

    def emit_localcode_coding(
        self,
        *,
        lab_name: str,
        order: dict,
        result: dict,
        country: str,
    ) -> dict | None:
        """PR 3c: emit LocalCode co-slice for Uncoded analytes.

        code = sanitized ASCII form of lab_name; display = sanitized
        formal Japanese name from the shared lab display table. Applying
        display sanitize here (not in loader) matches        boundary: loader supplies raw text, strategy applies user-
        facing rules per slot."""
        from clinosim.modules.output.fhir_r4.labs.coding_package import load_lab_coding_package

        pkg = load_lab_coding_package()
        if not pkg.is_available():
            return None
        raw_ja = self.localcode_text(lab_name=lab_name) or ""
        return {
            "system": pkg.localcode_system_uri(),
            "code": _sanitize_localcode_code(lab_name),
            "display": _sanitize_localcode_display(raw_ja),
        }

    def localcode_text(self, *, lab_name: str, **_kwargs: Any) -> str | None:
        """Return the Japanese display text for a lab that has no standard code, or None when the eCS package is
        not available."""
        from clinosim.modules.output.fhir_r4.labs.coding_package import load_lab_coding_package

        if not load_lab_coding_package().is_available():
            return None
        return uncoded_analyte_display(lab_name, "ja")


class InfectionLaboStrategy:
    """Deferred — JANIS master mapping required (TODO T67-M1).

    In PR 1..5, calling ``emit_codings`` MUST raise
    ``NotImplementedError``. Returning an Uncoded fallback would be a
    JP-CLINS spec violation (「感染症 5 項目該当なら共有項目 JLAC code
    必須」) and would silently look compliant. Explicit failure is
    safer. See TODO ``T67-I1``."""

    kind = LabCodingKind.INFECTION_LABO_JLAC10

    def emit_codings(
        self,
        *,
        lab_name: str,
        order: dict,
        result: dict,
        country: str,
    ) -> list[dict]:
        raise NotImplementedError(
            f"InfectionLaboStrategy is not implemented (analyte={lab_name!r}). "
            "See TODO T67-M1 / T67-I1. Falling back to UncodedStrategy would "
            "be a JP-CLINS spec violation — the applicability rule requires "
            "共有項目 JLAC code for infection-serology results, not Uncoded."
        )

    def emit_localcode_coding(self, **_kwargs: Any) -> dict | None:
        return None

    def localcode_text(self, **_kwargs: Any) -> str | None:
        return None


class CoreLaboStrategy:
    """CoreLabo JLAC10 slice — PR 3b real emit.

    memo §H.3 rev + user judgment (Option B, 2026-07-26):
    - method priority: ``998`` (method-agnostic, "測定法問わず" — the
      most honest choice given clinosim does not simulate specific
      measurement methods) → fallback ``999`` (other) → fallback any
    - material priority: numerically-largest material code (Option B)
      — for chemistry analytes this resolves to 023 (血清 serum) which
      matches Japanese standard-lab practice; for hematology-only
      analytes (WBC / Plt) there is only one material (019 EDTA whole
      blood) so the rule is vacuous
    - specimen back-derivation: the chosen code's material segment IS
      the JP_ObservationSampleMaterialCodeJLAC10_CS code (1-1 mapping,
      verified 2026-07-26 — no translation table needed)

    Also carries the LOINC secondary co-emission from ``LegacyJSLMStrategy``
    to preserve the JP dual-coding invariant (JLAC primary + LOINC
    interop, per DESIGN Global-symmetry principle; PR 4 will make the
    LOINC retain/drop decision explicit).

    Requires an installed JP-CLINS pkg (falls back to LegacyJSLM
    emission when the pkg is not available, so cohorts generated on a
    minimal install still get some coding rather than crash)."""

    kind = LabCodingKind.CORELABO_JLAC10

    def __init__(self) -> None:
        # Kept for the pkg-absent fallback path — CoreLabo emit requires
        # the eCS SD + CoreLabo CS from the JP-CLINS pkg; if either is
        # missing we defer to LegacyJSLM rather than crash mid-generate.
        self._legacy = LegacyJSLMStrategy()

    def emit_codings(
        self,
        *,
        lab_name: str,
        order: dict,
        result: dict,
        country: str,
    ) -> list[dict]:
        """Return the JLAC10 (Japanese lab test code) codings of a lab result from the JP eCS core-lab package, or
        the fallback
        codings when the analyte has no slice or the package is not installed."""
        from clinosim.modules.output.fhir_r4.labs.coding_package import load_lab_coding_package

        slice_name = _slice_name_for_analyte(lab_name)
        pkg = load_lab_coding_package()
        if slice_name is None or not pkg.is_available():
            # Defensive fallback — classifier should never route here without
            # a slice mapping, but if pkg missing we can't emit CoreLabo codes.
            return self._legacy.emit_codings(lab_name=lab_name, order=order, result=result, country=country)
        slice_info = pkg.slice_info(f"coreLaboJLAC10/{slice_name}")
        if slice_info is None or not slice_info.codes:
            return self._legacy.emit_codings(lab_name=lab_name, order=order, result=result, country=country)

        chosen = _select_corelabo_code(slice_info.codes)
        # Primary CoreLabo coding — Fixed display MUST come from the SD,
        # NOT designation_ja (dual-slot rule: coding.display =
        # canonical Fixed value, JP text goes into LocalCode display /
        # code.text via PR 3c).
        primary: dict[str, Any] = {
            "system": slice_info.slice_system,
            "code": chosen.code,
            "display": slice_info.fixed_display,
        }
        codings: list[dict] = [primary]
        # JP dual coding: keep LOINC secondary (mirrors LegacyJSLM's
        # dual-emit; PR 4 will formalize the retain decision as an ADR).
        loinc_code = lab_loinc(lab_name, order)
        if loinc_code:
            loinc_display = registry_display("loinc", loinc_code, "en") or lab_name
            codings.append(
                {
                    "system": get_system_uri("loinc"),
                    "code": loinc_code,
                    "display": loinc_display,
                }
            )
        return codings

    def emit_localcode_coding(
        self,
        *,
        lab_name: str,
        order: dict,
        result: dict,
        country: str,
    ) -> dict | None:
        """PR 3c: emit LocalCode co-slice for CoreLabo analytes.

        code = sanitized ASCII form of lab_name; display = sanitized
        Japanese name from the chosen CoreLabo code's ``designation_ja``
        (e.g. "カリウム(K)" for K, "白血球数" for WBC). Falls back to
        lab_name if designation missing (should not happen for CoreLabo
        analytes — all CS entries carry ja designation).
        """
        from clinosim.modules.output.fhir_r4.labs.coding_package import load_lab_coding_package

        slice_name = _slice_name_for_analyte(lab_name)
        pkg = load_lab_coding_package()
        if slice_name is None or not pkg.is_available():
            return None
        slice_info = pkg.slice_info(f"coreLaboJLAC10/{slice_name}")
        if slice_info is None or not slice_info.codes:
            return None
        chosen = _select_corelabo_code(slice_info.codes)
        raw_ja = chosen.designation_ja or lab_name
        return {
            "system": pkg.localcode_system_uri(),
            "code": _sanitize_localcode_code(lab_name),
            "display": _sanitize_localcode_display(raw_ja),
        }

    def localcode_text(self, *, lab_name: str, **_kwargs: Any) -> str | None:
        """Return the Japanese display text of the lab's core-lab JLAC10 code, or None when the analyte has no
        slice or the
        package is not available."""
        from clinosim.modules.output.fhir_r4.labs.coding_package import load_lab_coding_package

        slice_name = _slice_name_for_analyte(lab_name)
        pkg = load_lab_coding_package()
        if slice_name is None or not pkg.is_available():
            return None
        slice_info = pkg.slice_info(f"coreLaboJLAC10/{slice_name}")
        if slice_info is None or not slice_info.codes:
            return None
        return _select_corelabo_code(slice_info.codes).designation_ja or lab_name


def _select_corelabo_code(codes: tuple[LabCodeCandidate, ...]) -> LabCodeCandidate:
    """memo §H.3 rev + user Option B judgment (2026-07-26).

    1. Filter to ``method='998'`` (method-agnostic, the honest default
       for synthetic data that does not simulate specific methods).
       Fallback to ``method='999'`` (other) if no 998 exists;
       final fallback to any code (should not trigger — all 20
       CoreLabo analytes have 998 codes per pre-cover).
    2. Among the filtered candidates, pick the numerically-largest
       material code (Option B — for chemistry this resolves to 023
       血清 which matches standard Japanese lab practice).
    3. Within material + method, deterministic sort by full code for
       reproducibility across runs.
    """
    m998 = [c for c in codes if c.segments.method == "998"]
    pool = m998 or [c for c in codes if c.segments.method == "999"] or list(codes)
    # Numerically-largest material — Option B
    max_material = max(c.segments.material for c in pool)
    same_material = [c for c in pool if c.segments.material == max_material]
    # Deterministic tiebreak inside same material + method: sort by full code
    return sorted(same_material, key=lambda c: c.code)[0]


# --------------------------------------------------------------------------- #
# Classifier — clinosim analyte-name → coding kind (clinosim IP).
#
# This is the ONLY place clinosim-side mapping lives (per# memo license boundary: SD/CS-derived data stays in
# ``lab_coding_package``; clinosim's own analyte name → SD slice_name
# lookup stays here, commit-safe).
#
# PR 3a scope: classifier is implemented + unit-tested but NOT yet
# consumed by ``select_lab_coding_strategy`` (dispatcher is 1-line
# unchanged for byte-identical guarantee). PR 3b will bridge the
# classifier result into the dispatcher for CoreLabo-eligible analytes;
# PR 3c bridges Uncoded. Until then, the classifier's return values
# are verified by unit tests alone — production callsites of the
# dispatcher never see the new classification.


# clinosim internal analyte name → SD slice suffix (SD slice name is
# ``coreLaboJLAC10/<suffix>``). 20 entries — every JP analyte that
# resolves to a CoreLabo slice today.
#
# Glucose is INTENTIONALLY absent here — it maps to Uncoded (see below)
# because the upstream simulator does not carry fasting_state, so
# distinguishing BG / FBG / CBG is not currently possible. See TODO
# ``T67-Glucose-disambig``. Assigning Glucose to any single CoreLabo
# slice (e.g. ``bg``) would fabricate a semantic identity the data
# does not support (some emitted glucose is legitimately fasting or
# capillary); Uncoded is the honest classification under uncertainty.
ANALYTE_TO_SLICE_NAME: dict[str, str] = {
    "Creatinine": "cre",
    "K": "k",
    "Na": "na",
    "WBC": "wbc",
    "AST": "ast",
    "ALT": "alt",
    "CRP": "crp",
    "Hb": "hb",
    "BUN": "bun",
    "PT_INR": "pt-inr",
    "BNP": "bnp",
    "Plt": "plt",
    "Ca": "ca",
    "Albumin": "alb",
    "HbA1c": "hba1c-ngsp",
    "TG": "tg",
    "HDL": "hdl-c",
    "TC": "t-cho",
    "APTT": "aptt",
    "D_dimer": "dd",
}

# clinosim analytes explicitly known to have no CoreLabo slice —
# routed to Uncoded (spec-compliant fallback for standardization-not-possible).
# Enumerated (not implicit) so a NEW analyte added to the pipeline
# without a mapping decision triggers the completeness test in
# ``tests/unit/output/test_lab_coding_strategy.py`` — unmapped→UNCODED default
# is a safety net for the runtime, not a mechanism for silent takedowns.
_KNOWN_UNCODED_ANALYTES: frozenset[str] = frozenset(
    {
        # Arterial blood gas (4)
        "pH",
        "pCO2",
        "pO2",
        "HCO3",
        # Cardiac markers not in CoreLabo (2)
        "Troponin_I",
        "CK_MB",
        # Absolute neutrophil count (Issue #4688): the differential, no CoreLabo slice
        "ANC",
        # Metabolic / infection markers (5)
        "Lactate",
        "PCT",
        "TSH",
        "Fibrinogen",
        "eGFR",
        # Health-checkup body measurements (Issue #2300): no CoreLabo slice;
        # emitted Uncoded with their LOINC as the secondary coding.
        "BMI",
        "SBP",
        "DBP",
        # Glucose — needs disambig into bg/fbg/cbg but upstream does not
        # carry fasting_state today. Uncoded until T67-Glucose-disambig
        # lands data-pipeline changes.
        "Glucose",
    }
)


def _slice_name_for_analyte(lab_name: str) -> str | None:
    """Return the SD slice suffix (e.g. ``k`` for
    ``coreLaboJLAC10/k``) for a clinosim internal analyte name.
    Returns ``None`` for analytes with no CoreLabo slice — those route
    to Uncoded via ``_classify_analyte``."""
    return ANALYTE_TO_SLICE_NAME.get(lab_name)


@register_implementation("lab_coding", "loinc")
def _loinc_lab_coding(lab_name: str) -> LabCodingKind:
    """Every analyte coded from the lab code mapping (LOINC)."""
    return LabCodingKind.LEGACY_LOINC


def _classify_analyte(lab_name: str, country: str) -> LabCodingKind:
    """The coding kind for this (analyte, country) pair: the ``lab_coding``
    implementation the country profile names (Issue #3144) — US ``loinc``
    (``LEGACY_LOINC``), JP ``jp_clins`` (``CORELABO_JLAC10`` / ``UNCODED``)."""
    return LabCodingKind(implementation("lab_coding", country)(lab_name))


_STRATEGIES: dict[LabCodingKind, LabCodingStrategy] = {
    LabCodingKind.LEGACY_JSLM: LegacyJSLMStrategy(),
    LabCodingKind.LEGACY_LOINC: LegacyLOINCStrategy(),
    LabCodingKind.CORELABO_JLAC10: CoreLaboStrategy(),
    LabCodingKind.INFECTION_LABO_JLAC10: InfectionLaboStrategy(),
    LabCodingKind.UNCODED: UncodedStrategy(),
}


def select_lab_coding_strategy(lab_name: str, country: str) -> LabCodingStrategy:
    """Look up the strategy for this (analyte, country) pair: the strategy of
    the kind :func:`_classify_analyte` returns (Issue #3144) — US
    LegacyLOINC; JP CoreLabo (real 17-digit + Fixed display + LocalCode) or
    Uncoded (spec-pinned Uncoded slice + LOINC secondary + LocalCode), the
    latter also for unmapped JP analytes (safe default).

    LegacyJSLM remains registered as a defensive strategy for both
    CoreLabo and Uncoded pkg-absent fallback paths, and as the US-adjacent
    JP-analog for legacy callers. It is not routed to by the dispatcher.
    """
    return _STRATEGIES[_classify_analyte(lab_name, country)]
