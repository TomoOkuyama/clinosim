"""Looks up the display label (English and Japanese) of a complication, used by the narrative
documents and the order text. It sets the wording of complications in the generated output.

Display labels of complication tokens (Issue #3992).

The label of a complication token (``locale/shared/narrative_complications.yaml``,
English and Japanese) is read by the narrative documents and by the order text
the simulator writes; ``clinical_course`` owns the complication vocabulary, so
the one lookup lives here. It reads only ``clinosim.locale``.
"""

from __future__ import annotations

from clinosim.fired_counters import count


def complication_label(name: str, lang: str) -> str:
    """Return the localized display for a complication token from
    ``locale/shared/narrative_complications.yaml``.

    Lookup order: the requested language, then English, then the humanised
    token (``LocalizedTable`` with ``humanize_unknown=True``; code-mapping
    spec §6.4). An empty or whitespace-only token gives ``""``.

    Whitespace-tokens in the input (space-separated composite English
    complications authored in disease YAML, e.g.
    ``"urinary tract infection"``) collapse to underscore-slug lookup
    (``urinary_tract_infection``) so both forms resolve to the same
    entry — the same behaviour as the label lookup of the narrative.

    Every complication token the disease YAMLs emit has an ``en`` and a
    ``ja`` name (guard test ``test_complication_labels_3300``, Issue #3300),
    so the humanised slug of an unknown token is only the table's last
    fallback (code-mapping spec §6.4).
    """
    if not name:
        return ""
    key = "_".join(str(name).strip().lower().split())
    if not key:
        return ""
    count("complication.label.resolved")
    from clinosim.locale.loader import load_narrative_complications
    from clinosim.locale.table import LocalizedTable

    return LocalizedTable(
        "narrative_complications.complications", load_narrative_complications, humanize_unknown=True
    ).get(key, lang)
