"""Sub-RNG helpers for drug selection (Issue #439 P1).

Verifies `chronic_medication_seed(patient_id)` is a stable per-patient seed
(several layers derive the same chronic regimen from it).
"""

from __future__ import annotations

from clinosim.seeding import chronic_medication_seed


def test_chronic_medication_seed_deterministic_for_same_patient():
    a = chronic_medication_seed("POP-000001")
    b = chronic_medication_seed("POP-000001")
    assert a == b


def test_chronic_medication_seed_differs_across_patients():
    a = chronic_medication_seed("POP-000001")
    b = chronic_medication_seed("POP-000002")
    assert a != b, "different patient_id should yield different sub-seed"


def test_chronic_medication_seed_in_uint32_range():
    for pid in ("POP-000001", "POP-000042", "POP-999999"):
        s = chronic_medication_seed(pid)
        assert 0 <= s < 2**32
