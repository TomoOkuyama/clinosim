"""Per-section narrative renderers for the replacement-strategy
pipeline.

Second mechanical slice of the META #1633 P6 ``replacement_strategy``
decomposition (first was ``_replacement_localization.py``). Thirteen
pure helper functions that render per-concern narrative fragments
(chronic condition lists, newborn workup summaries, vitals-for-day,
supplemental oxygen status, medication lists, abnormal-lab digests,
lab trend / carry-forward tables, procedure summaries, stay-phase
labels) move from ``replacement_strategy.py`` to this sibling.

Zero behaviour change: ``replacement_strategy.py`` re-exports every
moved name via explicit ``from … import X as X`` aliases so (a)
external callers (``template_generator.py``'s
``_render_newborn_workup_summary`` import, tests, etc.) keep their
import path, and (b) mypy treats them as deliberately re-exported.
"""

from __future__ import annotations

from typing import Any

from clinosim.codes.ucum import ucum_prose
from clinosim.locale.free_text import localize_free_text
from clinosim.locale.i18n import t
from clinosim.locale.loader import lab_display
from clinosim.modules._shared import get_attr_or_key as _get
from clinosim.modules.document.narrative._localization import lab_value_text
from clinosim.modules.document.narrative._replacement_localization import (
    localize_oxygen_device,
    localize_token,
)
from clinosim.modules.document.narrative._state_change import Transition
from clinosim.modules.document.narrative._vitals_line import LLM_ARRIVAL, LLM_DAY, format_vitals_line
from clinosim.modules.document.narrative.template_generator import _filter_vitals_for_day


def _render_chronic_list(chronic: list, lang: str = "en", *, country: str) -> str:
    """chronic_conditions [{'code','system','severity','stage','onset_date'}, ...]
    → short comma-separated string of the form
    ``"<display> (<code>) (<stage>, <severity>)"``.

    session-88j Phase B: when ``lang == "ja"`` translates the severity
    token (mild/moderate/severe → 軽度/中等度/重度) inline so downstream
    LLM verbatim-copy behaviour lands natural Japanese instead of raw
    English tokens. Stage codes ("Stage 1", "G3b", "NYHA II") are
    intentionally kept as-is since those are the JA medical standard.

    Issue #1445: when the entry carries an explicit ``system`` field the
    display is resolved via :func:`clinosim.codes.lookup` and prepended
    to the code so the LLM does not have to guess the label from
    parametric memory (observed hallucination: G20 → "glaucoma", where
    G20 is Parkinson's disease and glaucoma is H40). Entries without a
    ``system`` field (legacy CIFs that stored resolved labels directly
    in ``code``) pass through unchanged for backward compatibility.
    """

    parts = []
    problem_codes = [str(c if isinstance(c, str) else _get(c, "code", "") or "") for c in (chronic or [])]
    for c in (chronic or [])[:15]:
        if isinstance(c, str):
            parts.append(c)
            continue
        code = _get(c, "code", "") or ""
        system = _get(c, "system", "") or ""
        stage = _get(c, "stage", "") or ""
        sev = _get(c, "severity", "") or ""
        sev = localize_token(sev, "severity", lang)
        detail = ""
        if stage and sev:
            detail = f" ({stage}, {sev})"
        elif stage:
            detail = f" ({stage})"
        elif sev:
            detail = f" ({sev})"
        # Issue #1445: resolve display when system is present. code_lookup
        # echoes the code back on miss (unmapped / fictional codes), so
        # guard against emitting a redundant "CODE (CODE)" string.
        # Issue #2994: the code the output emits for the condition and its
        # prose label (US dementia F03.90 "Dementia", not the internal F00
        # category title "Dementia in Alzheimer disease").
        display = ""
        if code and system:
            from clinosim.modules.document.narrative.renderers._shared_helpers import (
                chronic_condition_code,
                chronic_condition_label,
            )

            resolved = chronic_condition_label(code, country, lang, chronic_codes=problem_codes) or ""
            code = chronic_condition_code(code, country, chronic_codes=problem_codes)
            if resolved and resolved != code:
                display = resolved
        if display and code:
            parts.append(f"{display} ({code}){detail}")
        elif code:
            parts.append(f"{code}{detail}")
    return "; ".join(parts) if parts else ""


def _bilirubin_phrases(workup: dict, lang: str) -> list[str]:
    """The last transcutaneous bilirubin with its day of life, then the peak
    when higher (Issue #3564); only the peak for a workup with no dated series."""
    series = [e for e in workup.get("bilirubin_series") or [] if e.get("value_mg_dl") is not None]
    out: list[str] = []
    last_v: float | None = None
    if series:
        last = max(
            series, key=lambda e: (str(e.get("timestamp") or ""), e.get("day") if isinstance(e.get("day"), int) else -1)
        )
        last_v = float(last["value_mg_dl"])
        day = last.get("day")
        if isinstance(day, int):
            out.append(t("newborn.bilirubin_last", lang, v=last_v, day=day))
        else:
            out.append(t("newborn.bilirubin_last_undated", lang, v=last_v))
    try:
        peak = float(workup["bilirubin_peak"]) if workup.get("bilirubin_peak") is not None else None
    except (TypeError, ValueError):
        peak = None
    if peak is not None and (last_v is None or peak > last_v):
        out.append(t("newborn.bilirubin_peak", lang, v=peak))
    return out


def _render_newborn_workup_summary(
    workup: dict, lang: str = "en", *, birth: bool = False, screening_only: bool = False, bilirubin: bool = True
) -> str:
    """Issue #1404: one-line neonatal workup anchor for admission_hp
    narrative. Reads the projection built by
    ``context._build_newborn_workup`` and composes a JA/EN sentence
    citing the elements the LLM MUST weave into the HPI (Apgar) and
    A&P (Vitamin K / AABR / metabolic screen / bilirubin / CCHD /
    ophthalmic prophylaxis) sections.

    The metabolic screen is a dried blood spot reported days after the draw
    (Issue #3358): the status at the document's time comes from
    ``context.newborn_metabolic_status`` (``workup["metabolic_status"]`` once
    ``newborn_workup_known_at`` has limited the workup): "submitted, result
    pending" before the reported time, the result from it on.

    The bilirubin is the transcutaneous series: the last measurement with its
    day of life, and the peak when it is higher (Issue #3564). ``bilirubin=False``
    leaves it out (a note that states it in a sentence of its own).

    Missing elements drop silently — the summary always reflects what
    the CIF actually carries. Never fabricates a screening not run.
    """
    if not workup:
        return ""
    from clinosim.modules.document.narrative.context import newborn_metabolic_status

    parts: list[str] = []

    if birth:
        # Issue #3245: the birth data of the record (the LLM context).
        info = workup.get("birth") or {}
        days = info.get("gestational_age_days")
        if isinstance(days, int) and days > 0:
            parts.append(t("neonate_history.gestational_age", lang, weeks=days // 7, days=days % 7))
        if info.get("delivery_mode"):
            parts.append(t(f"neonate_history.delivery_mode.{info['delivery_mode']}", lang))
        if workup.get("birth_weight_kg"):
            parts.append(t("neonate_history.birth_weight", lang, kg=f"{float(workup['birth_weight_kg']):g}"))
        if workup.get("birth_length_cm"):
            parts.append(t("neonate_history.birth_length", lang, cm=f"{float(workup['birth_length_cm']):g}"))

    a1 = workup.get("apgar_1min")
    a5 = workup.get("apgar_5min")
    if (a1 is not None or a5 is not None) and not screening_only:
        a1_str = str(a1) if a1 is not None else "-"
        a5_str = str(a5) if a5 is not None else "-"
        parts.append(t("newborn.apgar_line", lang, a1=a1_str, a5=a5_str))

    if workup.get("has_aabr"):
        aabr = workup.get("aabr_outcome_key")
        parts.append(t(f"newborn.aabr_{aabr}" if aabr in ("pass", "refer") else "newborn.aabr_completed", lang))

    metabolic = workup.get("metabolic_status") or newborn_metabolic_status(workup, None)
    if metabolic == "pending":
        parts.append(t("newborn.tandem_ms_pending", lang))
    elif metabolic == "resulted":
        outcome = "refer" if workup.get("metabolic_outcome_key") == "refer" else "pass"
        parts.append(t(f"newborn.tandem_ms_resulted_{outcome}", lang))

    if bilirubin:
        parts.extend(_bilirubin_phrases(workup, lang))

    ru = workup.get("cchd_ru_spo2")
    le = workup.get("cchd_le_spo2")
    if ru is not None or le is not None:
        ru_str = f"{ru}%" if ru is not None else "-"
        le_str = f"{le}%" if le is not None else "-"
        parts.append(t("newborn.cchd_spo2_line", lang, ru=ru_str, le=le_str))

    if workup.get("has_vitamin_k"):
        parts.append(t("newborn.vitamin_k_admin", lang))

    if workup.get("has_ophthalmic"):
        parts.append(t("newborn.ophthalmic_prophylaxis", lang))

    if not parts:
        return ""
    sep = t("list_sep.semicolon", lang)
    return sep.join(parts)


def _render_vitals_for_day(vitals: list, day_index: int, encounter: object | None, lang: str) -> str:
    """Filter vitals to today and pick a summary of key numeric fields.

    v6 (2026-08-16): Uses the shared ``_filter_vitals_for_day`` helper,
    which honours the explicit ``day`` field when present and falls
    back to a timestamp-derived day offset otherwise. The v5 filter
    (day-field only) let admission-day vitals leak into every day's
    context because current CIF vitals leave ``day = None``.
    """
    filtered = _filter_vitals_for_day(vitals, day_index, encounter)
    picks: list[str] = []
    max_pick = 3
    for v in filtered:
        line = format_vitals_line(v, LLM_DAY, lang)
        if line:
            ts = _get(v, "recorded_datetime", "")
            picks.append((str(ts)[:19] + " " if ts else "") + line)
        if len(picks) >= max_pick:
            break
    return "; ".join(picks) if picks else ""


def _render_supplemental_oxygen_today(vitals: list, day_index: int, encounter: object | None, lang: str = "en") -> str:
    """If any vital today records supplemental oxygen, return a short
    descriptor for the LLM prompt (device + flow rate).

    v6 (2026-08-16): v5 context omitted this flag entirely — the LLM
    wrote "SpO2 89% だが酸素投与なしで安定" (POP-000075 doc-06)
    contradicting the on_supplemental_oxygen=True field on that day's
    vitals. Feeding the flag lets the prompt's Hard Rules keep the
    narrative consistent with the recorded therapy.

    session-88j Phase B: when ``lang == "ja"`` localizes the device
    label (nasal_cannula → 鼻カニューラ, oxygen_mask → 酸素マスク,
    etc.) so JA narratives no longer leak raw snake_case tokens
    (v14 review: 155 mentions).
    """
    filtered = _filter_vitals_for_day(vitals, day_index, encounter)
    for v in filtered:
        if not _get(v, "on_supplemental_oxygen"):
            continue
        device = _get(v, "oxygen_delivery_device") or "supplemental O2"
        device_str = localize_oxygen_device(str(device), lang)
        flow = _get(v, "oxygen_flow_rate_lpm")
        if flow is not None:
            try:
                flow_val = float(flow)
                return f"{device_str} {flow_val:g} L/min"
            except (TypeError, ValueError):
                pass
        return device_str
    return ""


def _render_first_vitals(vitals: list, lang: str) -> str:
    """First-recorded vitals (arrival vitals for ED)."""
    for v in vitals or []:
        line = format_vitals_line(v, LLM_ARRIVAL, lang)
        if line:
            return line
    return ""


def _render_med_names(meds: list, lang: str = "en") -> str:
    """List of medication display names, deduplicated, comma-joined.

    v7 (2026-08-17): when ``lang == "ja"``, resolves each drug name
    against the shared `load_narrative_display_dict` catalog (same source
    the FHIR emit uses). v6 fed raw English drug names into the JA
    prompt, so the LLM invented katakana approximations (アトロバスタチン
    ← Atorvastatin, エンラプリル ← Enalapril, カルベドロール ←
    Carvedilol, アモロジピン ← Amlodipine, ウァルファリン ← Warfarin —
    36 doc affected in v9 review). Feeding the canonical katakana
    upfront eliminates the transliteration guess.
    """
    names: list[str] = []
    seen: set[str] = set()
    for m in meds or []:
        name = _get(m, "name") or _get(m, "display_name") or _get(m, "drug_name") or _get(m, "medication")
        if isinstance(m, str):
            name = m
        if not name:
            continue
        localized = localize_free_text(str(name), lang)
        if localized and localized not in seen:
            names.append(localized[:60])
            seen.add(localized)
        if len(names) >= 12:
            break
    return "; ".join(names) if names else ""


def _render_active_meds(admins: list, day_index: int, lang: str = "en") -> str:
    """MedicationAdministration records active on the given day. Short list
    of unique drug names given today (progress_note context). v7: same
    JA localization as ``_render_med_names``."""
    names: list[str] = []
    seen: set[str] = set()
    for m in admins or []:
        d = _get(m, "day")
        if d is not None and d != day_index:
            continue
        name = _get(m, "drug_name") or _get(m, "medication") or _get(m, "name")
        if not name:
            continue
        localized = localize_free_text(str(name), lang)
        if localized and localized not in seen:
            names.append(localized[:60])
            seen.add(localized)
        if len(names) >= 12:
            break
    return "; ".join(names) if names else ""


def _render_abnormal_labs(
    lab_results: list,
    day_index: int | None,
    lang: str = "en",
    admission_datetime: Any = None,
    as_of: Any = None,
) -> str:
    """The notable flagged labs for LLM injection, worded and ranked exactly
    as the template Assessment words them (Issue #3230:
    ``_notable_labs.notable_lab_entries`` — one entry per analyte, critical
    and interpreted results first, reported precision, previous value).

    * ``day_index=None`` (discharge summary, outpatient): the whole record.
    * ``day_index=N`` (progress / shift notes): labs of hospital day N, the
      day computed from ``result_datetime`` and ``admission_datetime``;
      without ``admission_datetime`` the whole record.
    * ``as_of``: the document's authored time; later results are left out
      (Issue #3241).
    """
    from clinosim.modules.document.narrative._narrative_interpretation_thresholds import load_notable_lab_rules
    from clinosim.modules.document.narrative._notable_labs import notable_lab_entries

    day = day_index if admission_datetime is not None else None
    entries = notable_lab_entries(
        list(lab_results or []),
        admission_datetime,
        day,
        lang,
        limit=load_notable_lab_rules().max_items.llm_context,
        as_of=as_of,
    )
    return "; ".join(entries)


# _TREND_LABEL_JA / _TREND_LABEL_EN moved to
# `narrative_labels.yaml/lab_trend_direction:` (Phase 1d-62).
# Resolved via `resolve_localized_display` at emit time so adding a
# new locale is a data-only change.


def _render_lab_trend_today(
    lab_results: list,
    day_index: int,
    admission_datetime: Any,
    lang: str = "en",
) -> str:
    """For each lab measured today, one-line trend vs the closest earlier
    measurement of the same test. Session-90 addition — enables
    accurate 改善 / 悪化 / 不変 commentary in progress notes.

    Format (JA)::

        血糖 300 mg/dL [H] (前値 518 [critical] → 改善);
        HCO3 14.0 mmol/L [L] (前値 10.1 [L] → 改善)

    Format (EN)::

        Glucose 300 mg/dL [H] (prior 518 [critical] → improving);
        HCO3 14.0 mmol/L [L] (prior 10.1 [L] → improving)

    Skips ``initial`` entries (no prior to trend against; already
    covered by ``abnormal_labs_today``).
    """
    from clinosim.modules.document.narrative.lab_timeseries import lab_trend

    trend_rows = lab_trend(lab_results, admission_datetime, day_index)
    if not trend_rows:
        return ""
    from clinosim.locale.loader import load_narrative_labels, resolve_localized_display

    _direction_map = load_narrative_labels().get("lab_trend_direction", {})
    prior_word = t("list_sep.prior_word", lang)
    parts: list[str] = []
    for row in trend_rows:
        if row["direction"] == Transition.INITIAL:
            continue
        name = lab_display(str(row["name"]), lang)
        cur_flag_part = f" [{row['current_flag']}]" if row["current_flag"] else ""
        prior_flag_part = f" [{row['prior_flag']}]" if row["prior_flag"] else ""
        direction_label = resolve_localized_display(
            _direction_map.get(row["direction"]), lang, fallback=row["direction"]
        )
        parts.append(
            f"{name} {row['current_value']}{cur_flag_part} "
            f"({prior_word} {row['prior_value']}{prior_flag_part} → {direction_label})"
        )
        if len(parts) >= 8:
            break
    return "; ".join(parts)


def _render_lab_carry_forward(
    lab_results: list,
    day_index: int,
    admission_datetime: Any,
    lang: str = "en",
) -> str:
    """Latest known abnormal value per lab_name at day ``day_index``,
    including tests NOT measured today. Session-90 addition —
    represents the current known state so a progress note can reference
    yesterday's CRP if CRP was not redrawn today (real-EHR pattern).

    Skips tests measured today (already covered by
    ``abnormal_labs_today``) and tests without an H / L / critical flag
    on their latest measurement (LLM does not need to enumerate
    normalized tests).

    Format (JA)::

        HCO3 14.0 mmol/L [L] (day 5); K 5.5 mmol/L [H] (day 4)
    """
    from clinosim.modules.document.narrative.lab_timeseries import (
        day_of_lab,
        latest_by_lab_name,
    )

    latest = latest_by_lab_name(lab_results, admission_datetime, up_to_day=day_index)
    parts: list[str] = []
    for name, lab in latest.items():
        d = day_of_lab(lab, admission_datetime)
        if d == day_index:
            continue  # measured today — handled by abnormal_labs_today
        flag = _get(lab, "flag")
        if not flag:
            continue
        val = _get(lab, "value")
        unit = _get(lab, "unit") or ""
        if val is None:
            continue
        display_name = lab_display(str(name), lang)
        # Day is 0-indexed; caller-facing convention is 1-indexed hospital day.
        display_day = (d + 1) if d is not None else "?"
        val_str = lab_value_text(str(name), val, "", lang) if isinstance(val, str) else f"{val}"
        piece = f"{display_name} {val_str}"
        if unit:
            # Phase 1d-79: strip UCUM brackets / annotations for LLM context
            # (see _render_abnormal_labs comment).
            unit_disp = ucum_prose(unit)
            # Phase 1d-80: dedupe when unit collapses to the same string as
            # the localized name (see _render_abnormal_labs — pH case).
            if unit_disp and unit_disp.lower() != str(display_name).lower():
                piece += f" {unit_disp}"
        piece += f" [{flag}] ({t('narrative_text.lab_day', lang, day=display_day)})"
        parts.append(piece)
        if len(parts) >= 8:
            break
    return "; ".join(parts)


def _render_key_procedures(procedures: list) -> str:
    """List procedures performed during the stay for discharge_summary
    hospital_course context (v6 fix: LLM had no procedure facts to
    reference, producing generic "経過良好" summaries)."""
    names: list[str] = []
    seen: set[str] = set()
    for pr in procedures or []:
        name = _get(pr, "procedure_name") or _get(pr, "name") or _get(pr, "display_name")
        if not name:
            code = _get(pr, "code") or _get(pr, "procedure_code")
            name = str(code) if code else None
        if not name or name in seen:
            continue
        seen.add(name)
        d = _get(pr, "day")
        if d is not None:
            names.append(f"{name} (day {d})")
        else:
            names.append(str(name))
        if len(names) >= 8:
            break
    return "; ".join(names) if names else ""


def _render_vitals_range(vitals: list) -> str:
    """Min/max range of key vitals across the whole stay (BP, HR, T, SpO2).
    Feeds discharge_summary hospital_course so the LLM can say "T peaked
    at 39.1 on D3" instead of generic "経過良好"."""
    if not vitals:
        return ""
    fields = ("systolic_bp", "heart_rate", "temperature_celsius", "spo2")
    minmax: dict[str, tuple[float, float]] = {}
    for v in vitals:
        for f in fields:
            val = _get(v, f)
            if val is None:
                continue
            try:
                num = float(val)
            except (TypeError, ValueError):
                continue
            lo, hi = minmax.get(f, (num, num))
            minmax[f] = (min(lo, num), max(hi, num))
    if not minmax:
        return ""
    labels = {"systolic_bp": "sBP", "heart_rate": "HR", "temperature_celsius": "T", "spo2": "SpO2"}
    parts = []
    for f, (lo, hi) in minmax.items():
        parts.append(f"{labels[f]} {lo:g}-{hi:g}")
    return " / ".join(parts)


def _stay_phase(day_index: int, los_days: int, lang: str = "en") -> str:
    """Bucket day-of-stay into phase label the LLM can key off in prose.

    Phase 1d-79: JA output pre-localizes the label so the LLM's Rule 3
    verbatim-copy behavior surfaces natural JA prose (「急性期」等) rather
    than the raw English tokens (`middle / stabilisation phase`) leaking
    into JA narratives.
    """
    if los_days <= 1:
        return t("narrative_text.phase.single_day", lang)
    frac = (day_index + 1) / max(los_days, 1)
    if frac <= 0.34:
        return t("narrative_text.phase.acute", lang)
    if frac <= 0.66:
        return t("narrative_text.phase.middle", lang)
    if frac < 1.0:
        return t("narrative_text.phase.late", lang)
    return t("narrative_text.phase.discharge_day", lang)
