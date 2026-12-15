"""Person-name tables that are read at run time from a third-party package.

The Japanese surname and given-name lists are not bundled with clinosim. They
are read, when a Japanese run starts, from the data lists of the ``Faker``
package (MIT licence): ``faker.providers.person.ja_JP.Provider``. Only those
data lists are read. Faker's random generator and ``Faker.seed`` are never
used; the draw from the table stays with clinosim's own seeded generator
(``clinosim.modules.population.person_identity``), so the same options give
the same names on every platform.

Weights: Faker weights the surnames (``last_name_pairs``); its given names
(``first_name_male_pairs`` / ``first_name_female_pairs``) carry no weights, so
every given name gets the weight 1 (uniform).

The scripts: Faker gives the reading in katakana (the form the JP FHIR
``HumanName`` phonetic part needs), so no conversion is made.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

# The package name recorded as the source of the names in the generation log.
FAKER_PACKAGE = "faker"


def faker_version() -> str:
    """The installed Faker version, as recorded next to a generated cohort."""
    import faker

    return str(faker.VERSION)


def _entry(triple: tuple[str, str, str], weight: float) -> dict[str, Any]:
    """One name row: kanji, katakana reading, romaji and its draw weight."""
    kanji, kana, romaji = triple
    return {"kanji": kanji, "kana": kana, "romaji": romaji, "weight": float(weight)}


@lru_cache(maxsize=1)
def load_jp_names_from_faker() -> dict[str, Any]:
    """Build the JP name table (surnames, given_names_male, given_names_female) from Faker.

    The order of the rows is Faker's list order, which is fixed for a Faker
    version, so a seeded draw over the rows is reproducible.
    """
    from faker.providers.person.ja_JP import Provider

    surnames = [_entry(t, w) for t, w in Provider.last_name_pairs.items()]
    male = [_entry(t, 1.0) for t in Provider.first_name_male_pairs]
    female = [_entry(t, 1.0) for t in Provider.first_name_female_pairs]
    return {"surnames": surnames, "given_names_male": male, "given_names_female": female}


# Country code -> loader of a name table that is read at run time instead of from names.yaml.
RUNTIME_NAME_SOURCES = {"JP": load_jp_names_from_faker}


def runtime_name_source(country: str) -> dict[str, str] | None:
    """The package and version that supply ``country``'s names at run time, or None when the
    country's names come from its own ``names.yaml``."""
    from clinosim.countries import country_code

    try:
        code = country_code(country)
    except KeyError:
        return None
    return {"package": FAKER_PACKAGE, "version": faker_version()} if code in RUNTIME_NAME_SOURCES else None
