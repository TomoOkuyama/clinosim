#!/usr/bin/env python3
"""Build ``clinosim/locale/jp/names.yaml`` from Wikidata (CC0 1.0).

Every Japanese person in Wikidata (instance of human, citizen of Japan) is
counted, and the number of people bearing a name is the weight of that name.

* Surnames: the people of each family-name item are counted (the weight). The
  reading comes from the people themselves: a person's "name in kana" statement
  (P1814, ``さとう けんじ``) is split at its space into family and given reading;
  a family name keeps the readings that at least ``MIN_SURNAME_VOTES`` people
  support (so 中島 can be both なかじま and なかしま, in the observed ratio).
  A surname without such a reading is dropped.
* Given names: the person's label (family name + given name, without the
  disambiguating bracket) minus the family-name label is the kanji spelling;
  the second part of the kana statement is its reading. (kanji, reading, sex)
  triples are counted over people born in or after ``MIN_BIRTH_YEAR`` (the
  pool is for living patients, Wikidata also holds many historical people).
  The top ``--given-per-sex`` readings of each sex are taken separately, so the
  imbalance between the sexes in Wikidata does not leak into the pool; a
  spelling needs ``MIN_GIVEN_SUPPORT`` people. Names written only in kana are
  left out (the previous table was kanji only, and idols and voice actors are
  heavily over-represented among kana-only given names in Wikidata).

Usage::

    python scripts/build_jp_names_from_wikidata.py [--cache-dir DIR] [--refresh]
        [--surnames 1000] [--given-per-sex 400] [--output clinosim/locale/jp/names.yaml]

The raw query results are cached as CSV in ``--cache-dir`` (default
``.cache/jp_names_wikidata``, git-ignored) together with the query date; without
``--refresh`` the cache is reused, so the build is deterministic and offline.
The Wikidata query service is called with a generic User-Agent.
"""

from __future__ import annotations

import argparse
import csv
import datetime
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

ENDPOINT = "https://query.wikidata.org/sparql"
USER_AGENT = "clinosim-name-table-builder/1.0 (open-source synthetic health data project)"
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = ROOT / "clinosim" / "locale" / "jp" / "names.yaml"
DEFAULT_CACHE = ROOT / ".cache" / "jp_names_wikidata"

MALE = "http://www.wikidata.org/entity/Q6581097"
FEMALE = "http://www.wikidata.org/entity/Q6581072"
MIN_SURNAME_VOTES = 2  # people that must state the same reading of a surname
MIN_SURNAME_SHARE = 0.10  # share of a surname's readings a minor reading needs
MIN_GIVEN_SUPPORT = 2  # people that must bear the same (kanji, reading) spelling
MIN_BIRTH_YEAR = 1900
PEOPLE_FIELDS = ["p", "pl", "kana", "fn", "sex", "born"]
CHUNK = 25  # family-name items per people query

SURNAME_QUERY = """SELECT ?name ?label (COUNT(DISTINCT ?p) AS ?n) WHERE {
  ?p wdt:P27 wd:Q17; wdt:P31 wd:Q5; wdt:P734 ?name.
  ?name rdfs:label ?label FILTER(LANG(?label)="ja").
} GROUP BY ?name ?label ORDER BY DESC(?n) LIMIT %d"""

PEOPLE_QUERY = """SELECT DISTINCT ?p ?pl ?kana ?fn ?sex ?born WHERE {
  VALUES ?fn { %s }
  ?p wdt:P27 wd:Q17; wdt:P31 wd:Q5; wdt:P734 ?fn; wdt:P1814 ?kana.
  ?p rdfs:label ?pl FILTER(LANG(?pl)="ja").
  OPTIONAL { ?p wdt:P21 ?sex }
  OPTIONAL { ?p wdt:P569 ?bd BIND(YEAR(?bd) AS ?born) }
}"""

_KANA_ONLY = re.compile(r"^[ぁ-ゖァ-ヺー]+$")
_HAS_KANJI = re.compile(r"[㐀-䶿一-鿿々〆ヶ]")
_JP_NAME = re.compile(r"^[ぁ-ゖァ-ヺー㐀-䶿一-鿿々〆ヶ]+$")
_BRACKET = re.compile(r"\s*[(（].*$")


def run_query(query: str) -> list[dict[str, str]]:
    """POST one SPARQL query to Wikidata and return its CSV rows (retrying on throttling)."""
    data = urllib.parse.urlencode({"query": query}).encode()
    for attempt in range(6):
        request = urllib.request.Request(ENDPOINT, data=data, headers={"Accept": "text/csv", "User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                text = response.read().decode("utf-8")
            return list(csv.DictReader(text.splitlines()))
        except Exception as exc:  # network / throttling: back off and retry
            wait = 10 * (attempt + 1)
            print(f"query failed ({exc}); retry in {wait}s", file=sys.stderr)
            time.sleep(wait)
    raise RuntimeError("Wikidata query failed after retries")


def write_csv(path: Path, rows: list[dict[str, str]], fields: list[str]) -> None:
    """Write rows to a CSV file with the given columns."""
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path: Path) -> list[dict[str, str]]:
    """Read a cached CSV file."""
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def fetch(cache: Path, n_surnames: int, refresh: bool) -> str:
    """Fill the cache directory (unless it is complete) and return the query date.

    Each people chunk is stored as its own CSV file, so an interrupted run resumes where it stopped.
    """
    cache.mkdir(parents=True, exist_ok=True)
    meta_path = cache / "meta.json"
    if meta_path.exists() and not refresh:
        meta = json.loads(meta_path.read_text())
        if meta.get("surnames") == n_surnames:
            return str(meta["query_date"])
    surnames_path = cache / "surnames.csv"
    if refresh or not surnames_path.exists():
        for old in cache.glob("people_*.csv"):
            old.unlink()
        write_csv(surnames_path, run_query(SURNAME_QUERY % n_surnames), ["name", "label", "n"])
    ids = [r["name"] for r in read_csv(surnames_path)]
    for i in range(0, len(ids), CHUNK):
        part = cache / f"people_{i // CHUNK:03d}.csv"
        if part.exists():
            continue
        values = " ".join(f"<{u}>" for u in ids[i : i + CHUNK])
        write_csv(part, run_query(PEOPLE_QUERY % values), PEOPLE_FIELDS)
        print(f"people chunk {i // CHUNK + 1}/{-(-len(ids) // CHUNK)}", file=sys.stderr, flush=True)
        time.sleep(1)
    query_date = datetime.datetime.now(datetime.UTC).date().isoformat()
    meta_path.write_text(json.dumps({"query_date": query_date, "surnames": n_surnames}))
    return query_date


def to_katakana(text: str) -> str:
    """Convert hiragana to katakana (the long-vowel mark and katakana stay)."""
    return "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in text)


def clean_label(label: str) -> str:
    """Strip the bracketed disambiguation (``佐藤修一 (数学者)``) and whitespace of a label."""
    return _BRACKET.sub("", label).replace("　", "").replace(" ", "").strip()


@dataclass
class Person:
    """What the query returned about one person."""

    label: str
    fn: str
    kanas: set[str] = field(default_factory=set)
    sexes: set[str] = field(default_factory=set)
    born: set[int] = field(default_factory=set)


def build_tables(cache: Path, n_surnames: int, given_per_sex: int) -> dict[str, object]:
    """Apply the rules to the cached rows; return surname / given-name lists and coverage counts."""
    surname_rows = read_csv(cache / "surnames.csv")
    label_of = {r["name"]: r["label"] for r in surname_rows}
    count_of = {r["name"]: int(r["n"]) for r in surname_rows}

    # One record per person (the same person can repeat with several statements).
    people: dict[str, Person] = {}
    for part in sorted(cache.glob("people_*.csv")):
        for r in read_csv(part):
            rec = people.setdefault(r["p"], Person(label=r["pl"], fn=r["fn"]))
            rec.kanas.add(r["kana"])
            if r["sex"]:
                rec.sexes.add(r["sex"])
            if r["born"]:
                rec.born.add(int(float(r["born"])))

    surname_votes: dict[str, Counter[str]] = defaultdict(Counter)
    given_count: dict[str, Counter[tuple[str, str]]] = {MALE: Counter(), FEMALE: Counter()}
    for pid in sorted(people):
        rec = people[pid]
        surname = label_of[rec.fn]
        label = clean_label(rec.label)
        if not label.startswith(surname) or len(label) == len(surname):
            continue
        given_kanji = label[len(surname) :]
        sex = next(iter(rec.sexes)) if len(rec.sexes) == 1 else ""
        given_ok = (
            sex in (MALE, FEMALE)
            and bool(rec.born)
            and min(rec.born) >= MIN_BIRTH_YEAR
            and bool(_JP_NAME.match(given_kanji))
            and bool(_HAS_KANJI.search(given_kanji))
        )
        for kana in sorted(rec.kanas):
            parts = kana.replace("　", " ").split()
            if len(parts) != 2 or not all(_KANA_ONLY.match(p) for p in parts):
                continue
            fam_r, giv_r = (to_katakana(p) for p in parts)
            surname_votes[rec.fn][fam_r] += 1
            if given_ok:
                given_count[sex][(given_kanji, giv_r)] += 1

    surnames: list[dict[str, object]] = []
    dropped_no_reading = 0
    for fn in (r["name"] for r in surname_rows):
        label = label_of[fn]
        if not _JP_NAME.match(label):
            continue
        votes = surname_votes.get(fn)
        if not votes:
            dropped_no_reading += 1
            continue
        total = sum(votes.values())
        kept = [
            (k, v)
            for k, v in sorted(votes.items(), key=lambda kv: (-kv[1], kv[0]))
            if v >= MIN_SURNAME_VOTES and v / total >= MIN_SURNAME_SHARE
        ]
        if not kept:
            dropped_no_reading += 1
            continue
        kept_total = sum(v for _, v in kept)
        for kana, v in kept:
            surnames.append({"kanji": label, "kana": kana, "weight": max(1, round(count_of[fn] * v / kept_total))})
    # Several family-name items can carry the same kanji (and reading): they are one name.
    merged: dict[tuple[str, str], int] = {}
    for e in surnames:
        key = (str(e["kanji"]), str(e["kana"]))
        merged[key] = merged.get(key, 0) + int(e["weight"])  # type: ignore[call-overload]
    ordered = sorted(merged.items(), key=lambda kv: (-kv[1], kv[0]))
    top_names = {k for (k, _), _ in ordered}
    surnames = [{"kanji": k, "kana": r, "weight": w} for (k, r), w in ordered]

    given: dict[str, list[dict[str, object]]] = {}
    for sex, counter in given_count.items():
        by_reading: Counter[str] = Counter()
        for (_, reading), c in counter.items():
            by_reading[reading] += c
        top_readings = {r for r, _ in sorted(by_reading.items(), key=lambda kv: (-kv[1], kv[0]))[:given_per_sex]}
        entries = [
            {"kanji": k, "kana": r, "weight": c}
            for (k, r), c in counter.items()
            if r in top_readings and c >= MIN_GIVEN_SUPPORT
        ]
        entries.sort(key=lambda e: (-int(e["weight"]), str(e["kanji"]), str(e["kana"])))  # type: ignore[call-overload]
        given[sex] = entries
    return {
        "surnames": surnames,
        "male": given[MALE],
        "female": given[FEMALE],
        "persons": len(people),
        "dropped_no_reading": dropped_no_reading,
        "surname_items": len(surname_rows),
        "top_names": len(top_names),
    }


def render(tables: dict[str, object], query_date: str) -> str:
    """Render the YAML text (plain-language header + three lists)."""
    sur, male, female = tables["surnames"], tables["male"], tables["female"]
    assert isinstance(sur, list) and isinstance(male, list) and isinstance(female, list)
    header = f"""# What it is: Lists of Japanese family names and given names (kanji with katakana reading) with weights
#   that follow how many people in Wikidata bear each name.
# Affects: The names (and their katakana reading) of every generated Japanese person.
# Read by: clinosim/locale/loaders/demographics.py, used by clinosim/modules/population/.
# How to edit: Do not edit by hand; regenerate with `python scripts/build_jp_names_from_wikidata.py --refresh`
#   (needs network access; without --refresh it rebuilds from the cached query results). Each entry has kanji,
#   kana (katakana reading) and a weight; a higher weight is drawn more often.
# Units: weight is the number of Japanese people in Wikidata with the name (people with the family name for a
#   surname; people with that kanji spelling and reading of a given name, born {MIN_BIRTH_YEAR} or later, for a
#   given name). Only ratios matter. It is a proxy: Wikidata lists notable people, so it favours writers,
#   athletes, entertainers and the older generations, and it is not a population census.
# Source: Wikidata (https://www.wikidata.org/), CC0 1.0 Universal (public domain dedication), queried on
#   {query_date} through https://query.wikidata.org/sparql. Persons with citizenship of Japan; the reading is
#   the person's "name in kana" statement (property P1814) split into family and given part.
# Terms: Kanji = Chinese characters used in Japanese names. Katakana = the Japanese phonetic script. Reading =
#   how the name is pronounced. See docs/reference/glossary.md.
#
# Notes:
#   Surnames: the {len({e["kanji"] for e in sur})} most frequent family names that have a reading stated by at least
#   {MIN_SURNAME_VOTES} people; a name with two common readings appears once per reading, weight split in the
#   observed ratio. Given names: the top readings of each sex taken separately (so the sex imbalance of
#   Wikidata does not carry over); a kanji spelling needs at least {MIN_GIVEN_SUPPORT} people; names written only in
#   kana are left out. Entries: {len(sur)} surname, {len(male)} male, {len(female)} female.

"""

    def block(key: str, items: list[dict[str, object]]) -> str:
        lines = [f"{key}:"]
        for e in items:
            lines.append(f'  - {{kanji: "{e["kanji"]}", kana: "{e["kana"]}", weight: {e["weight"]}}}')
        return "\n".join(lines) + "\n"

    return (
        header
        + block("surnames", sur)
        + "\n"
        + block("given_names_male", male)
        + "\n"
        + block("given_names_female", female)
    )


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else "")
    ap.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    ap.add_argument("--refresh", action="store_true", help="query Wikidata again instead of using the cache")
    ap.add_argument("--surnames", type=int, default=1000, help="family names to query and keep at most")
    ap.add_argument("--given-per-sex", type=int, default=400, help="given-name readings kept per sex")
    ap.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = ap.parse_args(argv)
    query_date = fetch(args.cache_dir, args.surnames, args.refresh)
    tables = build_tables(args.cache_dir, args.surnames, args.given_per_sex)
    args.output.write_text(render(tables, query_date), encoding="utf-8")
    print(
        f"surname entries {len(tables['surnames'])}, male {len(tables['male'])}, female {len(tables['female'])};"  # type: ignore[arg-type]
        f" family-name items {tables['surname_items']}, dropped without reading {tables['dropped_no_reading']}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
