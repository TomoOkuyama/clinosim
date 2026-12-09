"""Issue #939 — cardiology / neurosurgery / GI-obstruction procedure dispatch.

Confirms that:
  1. Each of the five new dispatch rules fires at approximately the
     configured baseline probability (statistical sample of 500 encounters
     drawn from one stream).
  2. Emitted records carry the real MHLW K-code (JP) / AMA CPT code (US)
     so no downstream FHIR emit path drops them via the empty-code guard.
  3. The dispatch draws come from the caller's rng: the same rng state gives
     the same procedures, and the caller's rng advances.
"""

from __future__ import annotations

from datetime import datetime

import numpy as np
import pytest

from clinosim.modules.procedure.engine import (
    _ISSUE939_PROCEDURE_RULES,
    _ISSUE939_PROCEDURE_TYPES,
    generate_bedside_procedures,
)


class _AlwaysFires:
    """A generator whose ``random()`` is 0.0, so every rule whose probability is
    positive fires; every other draw is delegated to a real generator."""

    def __init__(self, seed: int = 0) -> None:
        self._rng = np.random.default_rng(seed)

    def random(self) -> float:
        return 0.0

    def __getattr__(self, name: str):
        return getattr(self._rng, name)


def _run_cohort(
    disease_id: str,
    country: str = "JP",
    n: int = 500,
    severity: str = "moderate",
) -> dict[str, int]:
    hits: dict[str, int] = {}
    rng = np.random.default_rng(20260101)
    for i in range(n):
        procs = generate_bedside_procedures(
            patient_id=f"PT-{i:04d}",
            encounter_id=f"ENC-POP-{i:06d}-D0-N0",
            disease_id=disease_id,
            admission_time=datetime(2025, 1, 1, 10, 0),
            severity=severity,
            rng=rng,
            country=country,
            performer_id="DR-1",
        )
        for p in procs:
            hits[p.procedure_type] = hits.get(p.procedure_type, 0) + 1
    return hits


@pytest.mark.unit
class TestIssue939DispatchRates:
    """Baseline probability × severity multiplier hits its expected rate."""

    def test_acute_mi_triggers_pci(self):
        # Moderate severity: multiplier = 1.0, so ~85% base_prob is undiluted.
        hits = _run_cohort("acute_mi", severity="moderate")
        pci = hits.get("coronary_pci", 0)
        # 500 draws @ p=0.85 → mean 425, sd sqrt(500*0.85*0.15) ≈ 8.
        # ±3σ window keeps flakes rare while catching regressions to 0.
        assert 400 <= pci <= 450, f"PCI hits {pci} outside [400,450]"

    def test_heart_failure_triggers_pacemaker(self):
        hits = _run_cohort("heart_failure_exacerbation", severity="moderate")
        pace = hits.get("pacemaker_implant", 0)
        # 500 @ p=0.10 → mean 50, sd ≈ 6.7. ±3σ ≈ [30, 70].
        assert 30 <= pace <= 70, f"pacemaker hits {pace} outside [30,70]"

    def test_hemorrhagic_stroke_triggers_craniotomy(self):
        hits = _run_cohort("hemorrhagic_stroke", severity="moderate")
        cranio = hits.get("craniotomy_hematoma_evacuation", 0)
        # 500 @ p=0.35 → mean 175, sd ≈ 10.7. ±3σ ≈ [143, 207].
        assert 140 <= cranio <= 210, f"craniotomy hits {cranio} outside [140,210]"

    def test_ileus_triggers_tube_and_resection(self):
        hits = _run_cohort("ileus", severity="moderate")
        tube = hits.get("ileus_tube_placement", 0)
        resect = hits.get("bowel_resection", 0)
        # 500 @ p=0.60 → mean 300, sd ≈ 11.
        assert 270 <= tube <= 330, f"ileus_tube hits {tube} outside [270,330]"
        # 500 @ p=0.20 → mean 100, sd ≈ 8.9.
        assert 75 <= resect <= 125, f"bowel_resection hits {resect} outside [75,125]"

    def test_pediatric_pneumonia_never_triggers_any_new_procedure(self):
        # Unrelated disease → none of the five new dispatches fire.
        hits = _run_cohort("bacterial_pneumonia", severity="moderate")
        for pt in _ISSUE939_PROCEDURE_TYPES:
            assert hits.get(pt, 0) == 0, f"{pt} fired for bacterial_pneumonia"


@pytest.mark.unit
class TestIssue939CodesAndCatalog:
    """Emitted records carry real MHLW / CPT codes; no empty-code drops."""

    @pytest.mark.parametrize(
        ("disease_id", "proc_type", "jp_code", "us_code"),
        [
            ("acute_mi", "coronary_pci", "K546", "92920"),
            ("heart_failure_exacerbation", "pacemaker_implant", "K597", "33208"),
            ("hemorrhagic_stroke", "craniotomy_hematoma_evacuation", "K1643", "61313"),
            ("ileus", "ileus_tube_placement", "J034", "44500"),
            ("ileus", "bowel_resection", "K719", "44140"),
        ],
    )
    def test_emitted_codes_match_catalog(self, disease_id, proc_type, jp_code, us_code):
        """With every rule firing, the emitted record of proc_type has the right code."""
        for country, expected in (("JP", jp_code), ("US", us_code)):
            procs = generate_bedside_procedures(
                patient_id="PT-0001",
                encounter_id="ENC-POP-000001-D0-N0",
                disease_id=disease_id,
                admission_time=datetime(2025, 1, 1, 10, 0),
                severity="moderate",
                rng=_AlwaysFires(),
                country=country,
                performer_id="DR-1",
            )
            matching = [p for p in procs if p.procedure_type == proc_type]
            assert matching, f"{proc_type} not emitted for {country}"
            for p in matching:
                assert p.procedure_code == expected, f"{proc_type} {country} code {p.procedure_code} != {expected}"
                assert p.procedure_code_jp == jp_code
                assert p.procedure_code_us == us_code

    def test_every_rule_matches_a_catalog_entry(self):
        """Guard against typo drift between rule table and catalog."""
        from clinosim.modules.procedure.engine import _BEDSIDE_PROCEDURES, _PROCEDURE_METADATA

        catalog_types = {p[0] for p in _BEDSIDE_PROCEDURES}
        for proc_type in _ISSUE939_PROCEDURE_TYPES:
            assert proc_type in catalog_types, f"{proc_type} missing from _BEDSIDE_PROCEDURES"
            assert proc_type in _PROCEDURE_METADATA, f"{proc_type} missing from _PROCEDURE_METADATA"

    def test_rule_table_uses_only_declared_types(self):
        for _match, rules in _ISSUE939_PROCEDURE_RULES:
            for proc_type, _prob in rules:
                assert proc_type in _ISSUE939_PROCEDURE_TYPES


@pytest.mark.unit
class TestIssue939DrawsFromTheCallersRng:
    """The dispatch loop draws from the rng it is given."""

    def test_the_callers_rng_is_advanced_by_the_dispatch(self):
        def post(disease_id: str) -> float:
            rng = np.random.default_rng(4242)
            generate_bedside_procedures(
                patient_id="PT-ISO",
                encounter_id="ENC-POP-000042-D0-N0",
                disease_id=disease_id,
                admission_time=datetime(2025, 1, 1, 10, 0),
                severity="moderate",
                rng=rng,
                country="JP",
                performer_id="DR-1",
            )
            return float(rng.random())

        # "acute_mi" draws the PCI rule from the rng; a disease with no rule draws nothing.
        untouched = float(np.random.default_rng(4242).random())
        assert post("no_such_disease") == untouched
        assert post("acute_mi") != untouched

    def test_dispatch_is_deterministic_across_calls(self):
        """Same rng state and inputs -> same emission."""
        args = dict(
            patient_id="PT-DET",
            encounter_id="ENC-POP-000123-D0-N0",
            disease_id="hemorrhagic_stroke",
            admission_time=datetime(2025, 1, 1, 10, 0),
            severity="severe",
            country="JP",
            performer_id="DR-1",
        )
        a = generate_bedside_procedures(rng=np.random.default_rng(9), **args)
        b = generate_bedside_procedures(rng=np.random.default_rng(9), **args)
        assert [(p.procedure_type, p.procedure_code, p.start_datetime, p.duration_minutes) for p in a] == [
            (p.procedure_type, p.procedure_code, p.start_datetime, p.duration_minutes) for p in b
        ]
