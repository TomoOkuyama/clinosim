"""Issue #5259: every anti-infective a protocol can write has to say what a child gets.

A drug that is not in ``pediatric_dosing.yaml`` keeps the adult strength the protocol wrote, so a
six-year-old was discharged on the adult dose of an antibiotic. The drugs a child is most often
given, and where an adult dose does the most harm, are the anti-infectives, so each one a protocol
writes needs a weight-based dose, a neonatal dose, a country override or an age below which it is
withheld.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[4]
_PROTOCOLS = (
    ROOT / "clinosim" / "modules" / "disease" / "reference_data",
    ROOT / "clinosim" / "modules" / "order" / "reference_data",
)
_DRUG_REF = re.compile(r"(?:drug_id|step_down):\s*([a-z0-9_]+)")
# Anti-infective classes of the drug catalog; a topical antimicrobial carries no
# milligram-per-kilogram dose and is left out.
_CLASSES = ("antibiotic", "antifungal", "antiviral")


def _catalog() -> dict[str, dict]:
    data = yaml.safe_load((ROOT / "clinosim" / "codes" / "data" / "drugs.yaml").read_text())
    return data["drugs"] if "drugs" in data else data


def _anti_infectives_written_by_protocols() -> set[str]:
    catalog = _catalog()
    anti = {
        drug
        for drug, entry in catalog.items()
        if isinstance(entry, dict) and any(str(c).split(".")[0] in _CLASSES for c in (entry.get("classes") or []))
    }
    written: set[str] = set()
    for directory in _PROTOCOLS:
        for path in sorted(directory.glob("*.yaml")):
            written |= set(_DRUG_REF.findall(path.read_text()))
    return anti & written


def _classified() -> set[str]:
    table = yaml.safe_load(
        (ROOT / "clinosim" / "modules" / "order" / "reference_data" / "pediatric_dosing.yaml").read_text()
    )
    known = set(table["drugs"]) | set(table.get("withheld_below_age_months") or {})
    known |= set(table.get("neonatal_drugs") or {})
    for country in (table.get("country_overrides") or {}).values():
        known |= set(country)
    return known


def test_every_anti_infective_a_protocol_writes_has_a_pediatric_rule() -> None:
    missing = sorted(_anti_infectives_written_by_protocols() - _classified())
    assert not missing, (
        "these anti-infectives are written by a protocol but say nothing about a child, so a minor "
        f"keeps the adult dose: {missing}. Give each one a mg/kg rule, a neonatal rule, a country "
        "override or an entry in withheld_below_age_months, quoting the label it comes from."
    )
