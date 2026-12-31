"""Issue #5260: the discharge antibiotic follows the stay's susceptibilities."""

from __future__ import annotations

from datetime import datetime

import pytest
import yaml

from clinosim.codes.drugs import drug_key
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.observation.microbiology import antibiotic_loinc_lookup, organism_snomed_codes
from clinosim.modules.order.culture_guided_discharge import (
    Isolate,
    is_judged,
    is_supported,
    load_culture_guided_rules,
    parenteral_days_left,
    reported_isolates,
    stay_intravenous_doses,
)
from clinosim.types import MicrobiologyResult, SusceptibilityResult
from clinosim.types.encounter import Order, OrderStatus, OrderType

pytestmark = pytest.mark.unit

E_COLI, S_AUREUS, E_FAECALIS = "112283007", "3092008", "78065002"
COLLECTED = datetime(2026, 3, 1, 8)


def _isolate(organism: str, specimen: str = "blood", **results: str) -> Isolate:
    return Isolate(organism=organism, specimen=specimen, collection_datetime=COLLECTED, results=results)


def test_every_grown_organism_is_listed() -> None:
    assert set(organism_snomed_codes()) <= set(load_culture_guided_rules().organisms)


def test_every_discharge_antibiotic_is_listed_for_some_organism() -> None:
    from pathlib import Path

    import clinosim.modules.disease.protocol as protocol_module

    listed = {d for drugs in load_culture_guided_rules().organisms.values() for d in drugs}
    for path in (Path(protocol_module.__file__).parent / "reference_data").glob("*.yaml"):
        block = ((yaml.safe_load(path.read_text()) or {}).get("drugs") or {}).get("discharge_oral")
        if not isinstance(block, dict):
            continue
        for country in ("us", "japan"):
            entries = block.get(country) or []
            for entry in [entries] if isinstance(entries, dict) else entries:
                name = entry.get("drug_id") or entry.get("drug_name")
                if is_judged(name):
                    assert drug_key(name) in listed, f"{path.stem} {country}: {name}"


def test_resistant_surrogate_refuses_the_drug() -> None:
    resistant = [_isolate(E_COLI, ciprofloxacin="R", trimethoprim_sulfamethoxazole="S")]
    assert not is_supported("levofloxacin", resistant, oral=True)
    assert is_supported("trimethoprim_sulfamethoxazole", resistant, oral=True)


def test_drug_without_a_result_on_the_organism_is_refused() -> None:
    enterococcus = [_isolate(E_FAECALIS, ampicillin="S", vancomycin="R")]
    assert not is_supported("levofloxacin", enterococcus, oral=True)
    assert is_supported("amoxicillin", enterococcus, oral=True)


def test_staph_aureus_in_blood_has_no_oral_drug() -> None:
    mssa = [_isolate(S_AUREUS, cefazolin="S", ciprofloxacin="S")]
    assert not is_supported("amoxicillin_clavulanate", mssa, oral=True)
    assert is_supported("cefazolin", mssa, oral=False)
    assert parenteral_days_left(mssa, datetime(2026, 3, 5)) == 10
    sputum = [_isolate(S_AUREUS, "sputum", cefazolin="S")]
    assert is_supported("amoxicillin_clavulanate", sputum, oral=True)
    assert parenteral_days_left(sputum, datetime(2026, 3, 5)) is None


def test_every_isolate_must_support_the_drug() -> None:
    isolates = [_isolate(E_COLI, ciprofloxacin="S"), _isolate(E_FAECALIS, ampicillin="S")]
    assert not is_supported("levofloxacin", isolates, oral=True)


def test_only_results_reported_by_the_discharge_count() -> None:
    loinc = antibiotic_loinc_lookup()["ciprofloxacin"]
    culture = MicrobiologyResult(
        specimen="blood",
        growth=True,
        organism_snomed=E_COLI,
        collected_datetime=COLLECTED,
        reported_datetime=datetime(2026, 3, 4),
        susceptibilities=[SusceptibilityResult(antibiotic_loinc=loinc, interpretation="R")],
    )
    assert reported_isolates([culture], datetime(2026, 3, 3)) == []
    assert reported_isolates([culture], datetime(2026, 3, 5))[0].results == {"ciprofloxacin": "R"}


def test_intravenous_doses_in_force() -> None:
    def order(name: str, status: OrderStatus) -> Order:
        return Order(order_type=OrderType.MEDICATION, display_name=name, status=status)

    doses = stay_intravenous_doses(
        [
            order("Meropenem 1g IV q12h", OrderStatus.PLACED),
            order("Vancomycin 1000mg IV daily", OrderStatus.STOPPED),
        ]
    )
    assert doses == {"meropenem": "1g IV q12h"}


def test_protocols_load() -> None:
    assert load_disease_protocol("sepsis").drugs["discharge_oral"]
