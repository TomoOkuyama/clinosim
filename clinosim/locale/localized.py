"""The one way to retrieve a localized string or field: the requested language, then English, then an
explicit fallback; never another language, a key or a code. It decides the language of every label
in the generated output.

Fallback order, for every localized source (code-mapping spec §6): the
requested language, then English, then the caller's explicit ``fallback``.
Never Japanese or another language, never the key, a raw code or a slug —
a missing English entry is a data bug that a test should catch. A language
slot present with ``""`` is intentionally empty and is returned as empty;
only an absent slot falls back (Issue #3339).

- ``localized(entry, lang, *, fallback)`` — a ``{lang: text}`` entry (a bare
  string is language-neutral and returned as is).
- ``localized_field(record, base, lang, *, fallback)`` — ``<base>_<lang>``
  fields on a dict or object; English is ``<base>_en`` or the bare ``<base>``.
- ``label(catalog, section, key, lang, *, fallback)`` — an entry of a
  vocabulary catalog ``{section: {key: {lang: text}}}``.

``lang`` is matched case-insensitively and may be a country code (``"JP"``),
which maps to its language through ``countries.lang_for``.

See Issue #2395.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from clinosim.countries import normalize_lang
from clinosim.modules._shared import get_attr_or_key

__all__ = ["label", "language_slot", "localized", "localized_field", "localized_or_none", "normalize_lang"]


def localized_or_none(entry: Any, lang: str | None) -> str | None:
    """Text of ``entry`` in ``lang``, else English; ``None`` when neither slot
    is a string. A slot present with ``""`` is an intentionally empty phrase
    (Japanese has no space after a full stop) and is returned as ``""``; only
    an absent slot falls back to English (code-mapping spec section 6)."""
    if isinstance(entry, str):
        return entry
    if not isinstance(entry, Mapping) or not entry:
        return None
    for key in (normalize_lang(lang), "en"):
        value = entry.get(key)
        if isinstance(value, str):
            return value
    return None


def localized(entry: Any, lang: str | None, *, fallback: str = "") -> str:
    """Text of ``entry`` in ``lang``, else English, else ``fallback``. An empty
    string in the requested language is returned as empty, not replaced by
    English (Issue #3339)."""
    text = localized_or_none(entry, lang)
    return fallback if text is None else text


def localized_field(record: Any, base: str, lang: str | None, *, fallback: str = "") -> str:
    """``record.<base>`` as a language map (data YAML, spec §3.1), else
    ``record.<base>_<lang>``, else English (``<base>_en`` or bare ``<base>``),
    else ``fallback``. ``record`` may be a mapping or an object."""

    entry = get_attr_or_key(record, base)
    if isinstance(entry, Mapping):
        return localized(entry, lang, fallback=fallback)

    def get(name: str) -> str:
        value = get_attr_or_key(record, name)
        return str(value) if value else ""

    code = normalize_lang(lang)
    # English is the language every record carries (the bare field or ``_en``),
    # so a request for English reads it directly; any other language tries its
    # own ``_<lang>`` field first. This is the language fallback rule, not a
    # country decision (guard: test_country_branches_are_data_4820).
    if code != "en":
        hit = get(f"{base}_{code}")
        if hit:
            return hit
    return get(f"{base}_en") or get(base) or fallback


def label(catalog: Mapping[str, Any], section: str, key: str, lang: str | None, *, fallback: str = "") -> str:
    """Entry ``catalog[section][key]`` in ``lang`` (then English, then ``fallback``)."""
    entries = catalog.get(section) if isinstance(catalog, Mapping) else None
    entry = entries.get(key) if isinstance(entries, Mapping) else None
    return localized(entry, lang, fallback=fallback)


def language_slot(entry: Any, lang: str | None) -> str:
    """The text of exactly ``lang`` in a language map, ``""`` when absent — no
    English fallback. For filling a record's per-language slot (CIF
    ``<base>_<lang>`` fields), where another language would be wrong
    (Issue #2508); display selection uses :func:`localized`."""
    if not isinstance(entry, Mapping):
        return ""
    value = entry.get(normalize_lang(lang))
    return value if isinstance(value, str) else ""
