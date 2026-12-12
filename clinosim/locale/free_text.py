"""Translates free-text medication and order strings into the output language by exact lookup, then by
replacing each known name inside the string, then by translating dosage, route and frequency terms.
It affects the wording of medication and order text in the generated output.

The translator was moved out of the FHIR layer and split by kind of name so the order, narrative
and FHIR layers share it (Issue #2367).

Translates a free-text medication / order string into the target language:
an exact lookup in the merged display dictionary (drug catalog names plus
the procedure-phrase, allergen, admin-form and imaging tables), then
replacement of every known name inside the string (longest first), then
dosage / route / frequency terms (``locale/shared/med_terms.yaml``).

It lives in the locale layer so the order, narrative and FHIR layers share
it without importing the FHIR output package. Each kind of name has its own
resolver over its own table (Issue #2408):

- ``localize_drug_name`` — drug catalog names, aliases and admin-form variants;
- ``localize_procedure_name`` — procedure phrases and imaging exams, exact
  match first; a composite procedure order string falls back to the
  free-text translator;
- ``localize_allergen_name`` — allergen and substance names;
- ``localize_free_text`` — every table, for genuinely free-text order strings.

Coded names do not come through here: a code's display is the code
system's own (``codes.display``, ``codes.snomed.snomed_display``).
"""

from __future__ import annotations

import re

from clinosim.countries import lang_for
from clinosim.locale.i18n import t
from clinosim.locale.loader import load_allergen_display_dict as _load_allergen_display_dict
from clinosim.locale.loader import load_dose_phrase_dict as _load_dose_phrase_dict
from clinosim.locale.loader import load_drug_display_dict as _load_drug_display_dict
from clinosim.locale.loader import load_med_terms as _load_med_terms
from clinosim.locale.loader import load_medication_order_phrase_dict as _load_medication_order_phrase_dict
from clinosim.locale.loader import load_narrative_display_dict as _load_narrative_display_dict
from clinosim.locale.loader import load_procedure_display_dict as _load_procedure_display_dict
from clinosim.locale.loader import resolve_localized_display
from clinosim.locale.localized import normalize_lang

# The language free text reaches the generator in; translation tables map
# from it, so text requested in this language is returned as written.
_SOURCE_LANG = "en"

__all__ = [
    "DOSAGE_PATTERNS_CACHE",
    "DRUG_PATTERNS_CACHE",
    "drug_name_patterns",
    "localize_allergen_name",
    "localize_dosage_terms",
    "localize_dose_text",
    "localize_drug_name",
    "localize_drug_name_for_country",
    "localize_free_text",
    "localize_procedure_name",
    "localize_rate_adjustment",
    "lookup_procedure_phrase",
    "split_rate_adjustment_suffix",
]


# Pattern caches for the localization hot paths. Keyed on `(id(dict), lang)`
# so `_load_med_terms.cache_clear()` (tests) transparently invalidates the
# derived pattern cache: the next loader call returns a fresh dict object,
# `id()` differs, and the compiled-pattern rebuild kicks in. The cache
# key includes ``lang`` so future non-JA locales share
# the same cache without collisions.
DOSAGE_PATTERNS_CACHE: dict[tuple[int, str], tuple[object, tuple[tuple[re.Pattern[str], str], ...]]] = {}
# Value keeps the table itself: an ``id`` is reused once its object is freed
# (a test's ``cache_clear()``), so a hit must also be the same table object.
DRUG_PATTERNS_CACHE: dict[int, tuple[dict[str, str], tuple[tuple[re.Pattern[str], str], ...]]] = {}


# An all-upper-case term of at most this many letters is an abbreviation (PRN,
# PO, IV, SC, IM, SL, NPO) matched case-sensitively; a longer one (WEEKLY) is a word.
_CASE_SENSITIVE_MAX_LEN = 3


def _dosage_term_patterns(lang: str = "ja") -> tuple[tuple[re.Pattern[str], str], ...]:
    """Pre-compile med-term (category + term) regex patterns once per process.

    Pre-#1062 the sort + ``re.compile`` ran on every
    ``localize_dosage_terms`` call — 183 terms × 104,581 calls on a JP
    p=1000 sim = ~19M compile operations, ~45s wall. Sorting
    descending-by-length once and returning the compiled patterns as a
    tuple lets the hot-path skip both.

    the per-language display is resolved via
    ``resolve_localized_display`` at compile time (not per-call), so
    adding a new locale extends the YAML with ``<lang>: <display>`` and
    ``localize_dosage_terms(text, "<lang>")`` picks it up. An entry
    with no ``<lang>`` slot and no ``en`` slot is dropped from the
    pattern list (nothing to substitute for that language).
    """
    tables = _load_med_terms()
    cache_key = (id(tables), lang)
    hit = DOSAGE_PATTERNS_CACHE.get(cache_key)
    if hit is not None and hit[0] is tables:
        return hit[1]
    patterns: list[tuple[re.Pattern[str], str]] = []
    # Category prefixes first, longest-match-wins, case-insensitive.
    for cat, entry in sorted(tables["categories"].items(), key=lambda x: -len(x[0])):
        display = resolve_localized_display(entry, lang, fallback="")
        if display and display != cat:
            patterns.append((re.compile(r"(?i)\b" + re.escape(cat) + r"\b"), display))
    # Dose/route/frequency terms: case-sensitive for the short all-caps
    # abbreviations (PRN, PO, IV, SC, ...) so the terminal-lower-case token "po"
    # in "clopidogrel" does not collide, case-insensitive otherwise (Issue #3562:
    # a stored "weekly" matches the table key WEEKLY).
    for term, entry in sorted(tables["terms"].items(), key=lambda x: -len(x[0])):
        display = resolve_localized_display(entry, lang, fallback="")
        if term == "days" and display and display != term:
            # Issue #4160: a duration suffix "x10 days" / "x 10 days" / "x1 day" reads as
            # the number plus this term's display ("10日間"), whichever way the source
            # spells the gap after ``x``. It sits just before the single word ``days``,
            # so a longer table key that holds the whole schedule still matches first.
            patterns.append((re.compile(r"(?i)\bx\s*(\d+)\s*days?\b"), r"\g<1>" + display))
        if not display or display == term:
            continue
        if term.isupper() and len(term) <= _CASE_SENSITIVE_MAX_LEN:
            patterns.append((re.compile(r"\b" + re.escape(term) + r"\b"), display))
        else:
            patterns.append((re.compile(r"(?i)\b" + re.escape(term) + r"\b"), display))
    compiled = tuple(patterns)
    DOSAGE_PATTERNS_CACHE[cache_key] = (tables, compiled)
    return compiled


def localize_dosage_terms(text: str, lang: str = "ja") -> str:
    """Translate common medical abbreviations and dosage terms to the
    target language. Word-level replacements with case-insensitive
    matching for common terms.

    the second parameter accepts any ISO-639-1
    code. When ``lang`` has no substitution entries (e.g. ``en``, or a
    locale that has not yet been populated in ``med_terms.yaml``) the
    input is passed through unchanged — no code branch is needed. The
    default remains ``"ja"`` to keep existing single-arg callers
    byte-identical during migration.
    """
    for pattern, display in _dosage_term_patterns(lang):
        text = pattern.sub(display, text)
    return text


# Rate-adjustment suffix pattern for continuous-infusion medications.
# Disease YAMLs (e.g. pulmonary_embolism.yaml Day-2 heparin drip) may emit
# `dose: "increase_rate_by_20%"` which upstream concatenates to display_name as
# `"Unfractionated_Heparin increase_rate_by_20%"`. That protocol notation belongs
# in dosageInstruction, not in medicationCodeableConcept.text — otherwise the
# code_mapping token loop fails to hit the base drug name and the coding is
# emitted uncoded.
_RATE_ADJUSTMENT_SUFFIX_RE = re.compile(
    r"\s*[_ ](increase|decrease)[_ ]rate[_ ]by[_ ](\d+)%\s*$",
    re.IGNORECASE,
)


def split_rate_adjustment_suffix(drug_name: str) -> tuple[str, str]:
    """Split a drug display name into (base_drug_name, rate_adjustment_note).

    Returns ("", "") for empty input; returns (drug_name, "") when no
    adjustment suffix is present.

    Examples::

        >>> split_rate_adjustment_suffix("Unfractionated_Heparin increase_rate_by_20%")
        ('Unfractionated_Heparin', 'increase rate by 20%')
        >>> split_rate_adjustment_suffix("Norepinephrine decrease rate by 15%")
        ('Norepinephrine', 'decrease rate by 15%')
        >>> split_rate_adjustment_suffix("Acetaminophen 500mg PO")
        ('Acetaminophen 500mg PO', '')
    """
    if not drug_name:
        return "", ""
    m = _RATE_ADJUSTMENT_SUFFIX_RE.search(drug_name)
    if not m:
        return drug_name, ""
    base = drug_name[: m.start()].rstrip(" _")
    direction = m.group(1).lower()
    percent = m.group(2)
    return base, f"{direction} rate by {percent}%"


def localize_rate_adjustment(note_en: str, country: str) -> str:
    """Localize an English rate-adjustment note produced by
    ``split_rate_adjustment_suffix`` into the country's language.

    Returns the input unchanged for English output, empty notes, or a
    language without the phrase (Issue #2273: "not US" is not "Japanese").
    """
    lang = lang_for(country)
    if not note_en or lang == _SOURCE_LANG:
        return note_en
    m = re.match(r"^(increase|decrease)[_ ]rate[_ ]by[_ ](\d+)%\s*$", note_en, re.IGNORECASE)
    if not m:
        return note_en
    return t(f"module_text.rate_{m.group(1).lower()}", lang, pct=m.group(2)) or note_en


def drug_name_patterns(ja_dict: dict[str, str] | None = None) -> tuple[tuple[re.Pattern[str], str], ...]:
    """Pre-compile the name substring regex list once per table (longest
    first, so the longest match wins). Pre-#1062 the sort + ``re.compile`` ran
    on every call — ~21M compile operations on a JP p=1000 sim. Keyed on the
    table object's ``id`` so a test's ``cache_clear()`` rebuilds it."""
    table = _load_drug_display_dict() if ja_dict is None else ja_dict
    cached = DRUG_PATTERNS_CACHE.get(id(table))
    if cached is not None and cached[0] is table:
        return cached[1]
    # Issue #3232: word-edge lookarounds instead of ``\b``, so a name that
    # ends in a symbol ("Dextrose 50%", "4-Factor PCC (Kcentra)") still matches
    # inside an order string; identical to ``\b`` for names that start and
    # end with a letter or digit.
    compiled = tuple(
        (re.compile(r"(?i)(?<!\w)" + re.escape(k) + r"(?!\w)"), v)
        for k, v in sorted(table.items(), key=lambda x: -len(x[0]))
    )
    DRUG_PATTERNS_CACHE[id(table)] = (table, compiled)
    return compiled


def _translate(text: str, table: dict[str, str], lang: str, *, keep_named: bool = False) -> str:
    """``text`` in ``lang`` over ``table`` (EN → ``lang``): exact match
    (case-insensitive, underscores as spaces, then without a ``category:``
    prefix), else every known name inside the string replaced (longest
    first); dosage / route / frequency terms are translated last.

    ``keep_named``: a name whose translation already appears in ``text`` is
    left as written (Issue #3260: the brand in "ケイツーシロップ (メナテトレノン
    2 mg 経口)" is not replaced by the generic the string already names)."""
    normalized = text.replace("_", " ")
    hit = table.get(normalized.lower())
    if hit:
        return localize_dosage_terms(hit, lang)
    cleaned = normalized.split(":", 1)[1].strip() if ":" in normalized else normalized
    hit = table.get(cleaned.lower())
    if hit:
        return localize_dosage_terms(hit, lang)
    result = normalized
    changed = False
    for pattern, value in drug_name_patterns(table):
        if keep_named and value in normalized:
            continue
        new_result, n = pattern.subn(value, result)
        if n > 0:
            result = new_result
            changed = True
    if changed or result != text:
        return localize_dosage_terms(result, lang).strip()
    return localize_dosage_terms(text, lang).strip()


def _target_lang(lang: str) -> str | None:
    """Normalized ``lang``, or ``None`` when text needs no translation into it."""
    code = normalize_lang(lang)
    return None if code == _SOURCE_LANG else code


_RATE_ADJUSTMENT_WHOLE_RE = re.compile(r"^(increase|decrease)[_ ]rate[_ ]by[_ ](\d+)%$", re.IGNORECASE)
_DOSE_SUFFIX_CACHE: dict[int, tuple[dict[str, str], re.Pattern[str] | None]] = {}


def _dose_suffix_pattern(table: dict[str, str]) -> re.Pattern[str] | None:
    """One regex over the dose phrase keys (longest first), anchored to the end
    of an order string and to a word start; cached per table object."""
    cached = _DOSE_SUFFIX_CACHE.get(id(table))
    if cached is not None and cached[0] is table:
        return cached[1]
    keys = sorted(table, key=len, reverse=True)
    pattern = re.compile(r"(?:^|(?<=\s))(" + "|".join(re.escape(k) for k in keys) + r")\s*$") if keys else None
    _DOSE_SUFFIX_CACHE[id(table)] = (table, pattern)
    return pattern


def _split_dose_phrase(order: str, lang: str) -> tuple[str, str] | None:
    """``(head, dose phrase in lang)`` when ``order`` ("drug dose") ends in a
    dose string that has a whole phrase (Issue #3428), else ``None``."""
    table = _load_dose_phrase_dict(lang)
    pattern = _dose_suffix_pattern(table)
    if pattern is None:
        return None
    normalized = order.replace("_", " ")
    m = pattern.search(normalized.lower())
    if m is None:
        return None
    return normalized[: m.start()].strip(), table[m.group(1)]


def localize_dose_text(text: str, lang: str) -> str:
    """A dose instruction in ``lang``. A dose string with a phrase of its own
    (``dose_phrases`` table, Issue #3428) reads as that phrase, looked up whole
    before any word substitution; a rate-change notation ("increase_rate_by_20%")
    reads as the instruction; the rest is term-substituted. English keeps the
    text but spells out a protocol slug."""
    code = normalize_lang(lang)
    key = text.replace("_", " ").strip().lower()
    if code != _SOURCE_LANG:
        hit = _load_dose_phrase_dict(code).get(key)
        if hit:
            return hit
    m = _RATE_ADJUSTMENT_WHOLE_RE.match(text.strip())
    if m:
        note = t(f"module_text.rate_{m.group(1).lower()}", code, pct=m.group(2))
        if note:
            return note
    return localize_dosage_terms(text, code)


def localize_drug_name_for_country(drug_name: str, country: str) -> str:
    """A drug name / medication order string in the country's language, over
    the drug table only (Issue #2408); unchanged for English output."""
    return localize_drug_name(drug_name, lang_for(country))


def localize_drug_name(drug_name: str, lang: str) -> str:
    """``drug_name`` (a drug name or medication order string) in ``lang``
    over the drug table: catalog names and aliases plus admin-form variants
    (Issue #2458). English keeps the name except that a protocol slug is
    spelled out (Issue #2650); unchanged for a language with no entries —
    a new language is a ``names.<lang>`` / ``<lang>:`` column in the tables,
    with no code change."""
    target = _target_lang(lang)
    if not drug_name:
        return drug_name
    # Issue #3025: a rate-adjustment notation ("Heparin increase_rate_by_20%")
    # reads as the instruction in the output language.
    base, rate_note = split_rate_adjustment_suffix(drug_name)
    if rate_note:
        m = re.match(r"^(increase|decrease) rate by (\d+)%$", rate_note)
        note = t(f"module_text.rate_{m.group(1)}", normalize_lang(lang), pct=m.group(2)) if m else rate_note
        return f"{localize_drug_name(base, lang)} {note}".strip()
    if target is None:
        # Issue #2650: English keeps the name but spells out a protocol slug
        # ("IV_fluid: NS" -> "IV fluids: NS") from the med_terms ``en`` slots.
        return localize_dosage_terms(drug_name, normalize_lang(lang))
    # Issue #3398: a supportive order filed as a drug order ("type: detail")
    # with a phrase of its own reads as that phrase, not as a word-by-word
    # substitution.
    phrase = _load_medication_order_phrase_dict(target).get(_phrase_key(drug_name))
    if phrase:
        return phrase
    # Issue #3428: an order string "drug dose" whose dose has a whole phrase
    # reads the drug by name and the dose as that phrase.
    split = _split_dose_phrase(drug_name, target)
    if split is not None:
        head, dose = split
        named = _translate(head, _load_drug_display_dict(target), target, keep_named=True) if head else ""
        return f"{named} {dose}".strip()
    return _translate(drug_name, _load_drug_display_dict(target), target, keep_named=True)


_LEADING_SLUG = re.compile(r"^[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+")


_ORDER_TYPE_PREFIX = re.compile(r"^([A-Za-z][A-Za-z0-9_]*):\s*\S")


def _phrase_key(name: str) -> str:
    """The procedure table's lookup form of ``name``: "_" as a space, trimmed,
    lower-case."""
    return name.replace("_", " ").strip().lower()


def lookup_procedure_phrase(name: str, lang: str) -> str | None:
    """The procedure phrase table's entry for ``name`` in ``lang``, or ``None``.
    The whole "type: detail" order string is looked up first (Issue #3398: the
    phrase then carries the type's label and the detail's parameters), then the
    detail after the colon alone. No word-by-word translation."""
    target = _target_lang(lang)
    if not name or target is None:
        return None
    table = _load_procedure_display_dict(target)
    key = _phrase_key(name)
    return table.get(key) or (table.get(key.split(":", 1)[1].strip()) if ":" in key else None)


def localize_procedure_name(name: str, lang: str) -> str:
    """``name`` of a procedure or examination in ``lang``: the procedure /
    imaging table's entry, else (a composite order string such as "O2: Nasal
    cannula SpO2 >= 94%") the free-text translator. English keeps the name but
    spells out a protocol slug (Issue #2627). An order string "type: detail"
    whose type is a named order category but whose detail has no phrase reads
    as the category's name alone (Issue #3398), never as a word-by-word
    substitution of the English detail."""
    target = _target_lang(lang)
    if not name:
        return name
    if target is None:
        # A protocol slug with an English phrase in the procedure phrase table
        # ("NIV_BiPAP", or "NIV_BiPAP (IPAP 14 / EPAP 6 cmH2O)" with its
        # setting) reads as that phrase, never as the slug.
        en_table = _load_procedure_display_dict("en")
        hit = en_table.get(_phrase_key(name))
        if hit:
            return hit
        head, sep, tail = name.partition(" (")
        hit = en_table.get(_phrase_key(head)) if sep else None
        if hit:
            return f"{hit} ({tail}"
        # Issue #2627: English spells out a protocol slug ("IV_access: ..." ->
        # "IV access: ...") like drug names do (Issue #2650).
        return localize_dosage_terms(name, normalize_lang(lang))
    # Issue #3398: the whole "type: detail" key is tried before the leading
    # type is translated, or such a key could never match.
    hit = lookup_procedure_phrase(name, target)
    if hit:
        return localize_dosage_terms(hit, target)
    typed = _ORDER_TYPE_PREFIX.match(name)
    if typed:
        category = localize_dosage_terms(typed.group(1), target)
        if category != typed.group(1):
            return category
    # Issue #3025: a leading procedure slug ("compression_stocking: ...")
    # takes its med_terms name first, so the free-text pass below does not
    # translate it word by word.
    lead = _LEADING_SLUG.match(name)
    if lead:
        named = localize_dosage_terms(lead.group(0), target)
        if named != lead.group(0):
            name = named + name[lead.end() :]
    return localize_free_text(name, target)


def localize_allergen_name(name: str, lang: str) -> str:
    """``name`` of an allergen or substance in ``lang`` (the allergen table),
    else ``name``. Unchanged for English."""
    target = _target_lang(lang)
    if not name or target is None:
        return name
    return _load_allergen_display_dict(target).get(name.replace("_", " ").strip().lower()) or name


def localize_free_text(text: str, lang: str) -> str:
    """Translate a genuinely free-text order string into ``lang`` over every
    name table (Issue #2367). Unchanged for English and for a language with
    no entries."""
    target = _target_lang(lang)
    if not text or target is None:
        return text
    return _translate(text, _load_narrative_display_dict(target), target)
