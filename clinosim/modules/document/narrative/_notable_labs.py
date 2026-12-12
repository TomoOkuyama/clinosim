"""Words the notable lab results of a note (the progress-note assessment line and the LLM context): `<name> <value>
<unit> [<flag>]` with the prior value, at the analyte's reported precision, and a count of the results left out.

One wording for the progress-note Assessment ("Notable labs today: ...") and
the LLM context (``abnormal_labs_today`` / ``abnormal_labs_during_stay``):
the analytes :func:`lab_timeseries.select_notable_labs` picks, each as
``<name> <value> <unit> [<flag>] (<prior value>; <finding>)`` at the
analyte's reported precision, capped with a count of the rest.

Background: see Issue #3230 for the discussion behind this module.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from clinosim.codes.ucum import ucum_prose
from clinosim.locale.i18n import t
from clinosim.locale.loader import lab_display
from clinosim.modules._shared import get_attr_or_key as _get
from clinosim.modules.document.narrative._localization import _localize_lab_flag, lab_value_text
from clinosim.modules.document.narrative.lab_timeseries import NotableLab, select_notable_labs

__all__ = ["lab_unit_text", "notable_lab_entries", "notable_lab_entry"]


def lab_unit_text(raw_name: str, unit: str, lang: str) -> str:
    """The unit to print after a result (``" mg/dL"``, with its leading
    space), ``""`` for a dimensionless result (PT-INR) or a scale that is its
    own name (pH: unit "[pH]")."""
    unit_disp = ucum_prose(unit) if unit else ""
    if unit_disp and unit_disp.lower() == str(lab_display(raw_name, lang)).lower():
        return ""
    return f" {unit_disp}" if unit_disp else ""


def notable_lab_entry(item: NotableLab, lang: str) -> str:
    """Word one notable lab result for a note: `<name> <value> <unit> [<flag>]`, followed in brackets by the prior value
    and the finding when they are known.

    `lang` is the note's language (`en` or `ja`); the value is shown at the analyte's reported precision.
    """
    lab = item.lab
    raw_name = str(_get(lab, "lab_name") or _get(lab, "name") or "")
    unit = str(_get(lab, "unit") or "")
    name = lab_display(raw_name, lang)
    unit_part = lab_unit_text(raw_name, unit, lang)
    flag = _localize_lab_flag(str(_get(lab, "flag") or ""), lang)
    text = f"{name} {lab_value_text(raw_name, _get(lab, 'value'), unit, lang)}{unit_part} [{flag}]"
    details: list[str] = []
    if item.prior_value is not None:
        details.append(f"{t('list_sep.prior_word', lang)} {lab_value_text(raw_name, item.prior_value, unit, lang)}")
    if item.finding:
        details.append(t(f"lab_finding.{item.finding}", lang))
    if details:
        text += f" ({t('list_sep.semicolon', lang).join(details)})"
    return text


def notable_lab_entries(
    lab_results: list[Any],
    admission_datetime: Any,
    day_index: int | None,
    lang: str,
    *,
    limit: int,
    as_of: datetime | None = None,
) -> list[str]:
    """The worded notable labs of hospital day ``day_index`` (``None``: the
    whole record) known at ``as_of``: at most ``limit`` analytes, then one
    ``progress.notable_labs_more`` entry counting the rest."""
    picks = select_notable_labs(lab_results, admission_datetime, day_index, as_of=as_of)
    entries = [notable_lab_entry(item, lang) for item in picks[:limit]]
    rest = len(picks) - limit
    if rest > 0:
        entries.append(t("progress.notable_labs_more", lang, count=rest))
    return entries
