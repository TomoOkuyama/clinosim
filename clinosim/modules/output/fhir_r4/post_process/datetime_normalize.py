"""Datetime / period / instant field normalization for FHIR resources.

Extracted from ``_fhir_post_process.py`` (Issue #555 PR3, folds Issue #556).
Universal walker that rewrites string-typed datetime / instant / period
fields to the country-appropriate TZ suffix.
"""

from __future__ import annotations

from clinosim.modules._shared import practitioner_name

# feedback FB-F1: 全 emit resource で dateTime / instant field を
# TZ 付与に正規化する post-emit normalization pass。builders 個別修正の代替。
# 対象 field は FHIR R4 で dateTime / instant 型を持つ known-name 一覧。
_DATETIME_FIELDS = frozenset(
    (
        # top-level dateTime
        "authoredOn",
        "effectiveDateTime",
        "performedDateTime",
        "date",
        "started",
        "receivedTime",
        "recordedDate",
        "onsetDateTime",
        "occurrenceDateTime",
        "abatementDateTime",
        "assertedDate",
        "authored",
        "assertedDateTime",
        "created",  # CarePlan.created (Issue #4830)
        "collectedDateTime",  # Specimen.collection.collectedDateTime (nested)
        "time",  # attester.time / Provenance.recorded など
        # instant type
        "issued",
        "recorded",
        "createdOn",
        "sent",
        "lastUpdated",
    )
)


_PERIOD_FIELDS = frozenset(("start", "end"))


# Period-typed dict keys the walker treats as `{"start": ..., "end": ...}` sub-objects.
# Issue #570 audit: `performedPeriod` / `effectivePeriod` / `occurrencePeriod` were
# recursed but their `start`/`end` were not in `_DATETIME_FIELDS`, so JST leaked
# through them on US cohorts. Enumerated here as a single source of truth.
_PERIOD_KEYS = frozenset(
    (
        "period",
        "validityPeriod",
        "servicedPeriod",
        "performedPeriod",
        "effectivePeriod",
        "occurrencePeriod",
        "authoredOnPeriod",
        "boundsPeriod",  # Timing.repeat (Issue #3042)
        "collectedPeriod",
        "timingPeriod",
        "valuePeriod",
    )
)


def _is_period_key(key: str) -> bool:
    """A Period-typed element (Issue #3042): one listed in ``_PERIOD_KEYS``,
    or any ``period`` / ``*Period`` element (FHIR R4 names every Period-typed
    element so; ``timing.repeat.boundsPeriod`` was missed, keeping a JST end
    and an offset-less start in US output)."""
    return key in _PERIOD_KEYS or key == "period" or key.endswith("Period")


# instant 型 field(秒精度+TZ 必須)
_INSTANT_FIELDS = frozenset(("issued", "lastUpdated"))


def _normalize_dt(v, country: str, want_instant: bool = False):
    """string dateTime → country-specific TZ suffix 付与 / rewrite。

    Issue #570 locale gate: builders unconditionally emit ``+09:00`` (JST) via
    ``to_fhir_datetime`` / ``to_fhir_instant``. This walker then rewrites the
    suffix per country: JP keeps ``+09:00``; other cohorts (US default) get
    ``Z`` (UTC neutral). Other pre-existing TZ suffixes (e.g. ``-05:00``) are
    preserved as-is.
    """
    from clinosim.modules.output.fhir_r4.lib.fhir_time import truncate_fraction, tz_suffix_for_country

    tz = tz_suffix_for_country(country)
    if not isinstance(v, str) or not v:
        return v
    v = truncate_fraction(v)  # whole seconds only (Issue #3698)
    # date-only YYYY-MM-DD は通す(FHIR date 型として valid)
    if len(v) == 10 and v[4] == "-" and v[7] == "-":
        if want_instant:
            # instant 要求 → 秒 + TZ 補完
            return f"{v}T00:00:00{tz}"
        return v
    if "T" not in v:
        return v  # 空 or 非 datetime 形式は不変
    # 既に JST suffix — country が JP なら維持、それ以外は country の TZ に rewrite。
    if v.endswith("+09:00"):
        return v if tz == "+09:00" else v[:-6] + tz
    # 他 TZ (Z, -05:00 等) は既に explicit なので変更しない (builder or upstream 意図)。
    if v.endswith("Z") or (len(v) >= 6 and v[-6] in "+-" and v[-3] == ":"):
        return v
    # TZ 無し → country の TZ を付与。秒欠落補完 (instant 用)。
    if want_instant and v.count(":") == 1:
        v = v + ":00"
    return v + tz


def _normalize_dt_fields(resource, country: str) -> None:
    """resource dict を再帰 walk、_DATETIME_FIELDS / _INSTANT_FIELDS / Period を正規化。

    Issue #570: threads ``country`` through so US cohorts append UTC (``Z``)
    instead of JST (``+09:00``). Callers with country in scope must pass it;
    the default `""` falls back to UTC (safest neutral).
    """
    if isinstance(resource, dict):
        for k, v in list(resource.items()):
            if k in _INSTANT_FIELDS and isinstance(v, str):
                resource[k] = _normalize_dt(v, country, want_instant=True)
            elif k in _DATETIME_FIELDS and isinstance(v, str):
                resource[k] = _normalize_dt(v, country)
            elif _is_period_key(k) and isinstance(v, dict):
                for pk in _PERIOD_FIELDS:
                    if pk in v:
                        v[pk] = _normalize_dt(v[pk], country)
                _normalize_dt_fields(v, country)
            elif isinstance(v, (dict, list)):
                _normalize_dt_fields(v, country)
    elif isinstance(resource, list):
        for item in resource:
            _normalize_dt_fields(item, country)


def _normalize_dt_and_fill_practitioner_display(resource, country: str, roster_map: dict[str, dict] | None) -> None:
    """Combined single-pass tree walker (perf fusion of
    ``_normalize_dt_fields`` + ``_populate_practitioner_reference_display``).

    Both walkers traverse the whole resource tree visiting every nested
    dict / list. Fusing them halves the recursion overhead (profile
    2026-10-17: 374M + 176M = 550M `_walk` calls on p=2000 5-year;
    fused ≈ 374M + skip of the duplicate datetime walk → ~85s saved).

    Semantics preserved exactly:
    - Practitioner reference display: fill ``display`` on
      ``{"reference": "Practitioner/<id>", ...}`` dicts that are
      missing a non-empty ``display``. Resolve via ``roster_map``;
      silence when the id is absent (no fabrication).
    - Datetime / instant / period: rewrite TZ suffix per country.
    """
    _fill_pract = roster_map is not None and bool(roster_map)

    def _walk(node) -> None:
        if isinstance(node, dict):
            # Practitioner reference display (same check as the pre-
            # fusion _populate_practitioner_reference_display walker).
            if _fill_pract:
                ref = node.get("reference")
                if isinstance(ref, str) and ref.startswith("Practitioner/") and not node.get("display"):
                    display = practitioner_name(ref[len("Practitioner/") :], roster_map)
                    if display:
                        node["display"] = display
            # Datetime / instant / period normalization.
            # The type is tested first: most values are plain strings and numbers (Issue #5156).
            for k, v in list(node.items()):
                if isinstance(v, str):
                    if k in _INSTANT_FIELDS:
                        node[k] = _normalize_dt(v, country, want_instant=True)
                    elif k in _DATETIME_FIELDS:
                        node[k] = _normalize_dt(v, country)
                elif isinstance(v, dict):
                    if _is_period_key(k):
                        for pk in _PERIOD_FIELDS:
                            if pk in v:
                                v[pk] = _normalize_dt(v[pk], country)
                    _walk(v)
                elif isinstance(v, list):
                    _walk(v)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    _walk(resource)
