"""``latent_at`` reads a history reloaded from CIF JSON (snapshots as dicts)
the same way as a simulated one (YearSnapshot objects); the incremental
snapshot workflow failed with "'dict' object has no attribute 'year'"."""

from datetime import date
from types import SimpleNamespace

from clinosim.modules.longitudinal.engine import latent_at


def test_dict_snapshots() -> None:
    person = SimpleNamespace(
        longitudinal_history=[
            {"year": 2025, "continuous": {"hba1c": 6.1}},
            {"year": 2026, "continuous": {"hba1c": 6.4}},
        ]
    )
    assert latent_at(person, date(2026, 3, 1), "hba1c") == 6.4
    assert latent_at(person, 2024, "hba1c") == 6.1
    assert latent_at(person, 2027, "hba1c") is None
    assert latent_at(person, 2026, "ldl") is None
