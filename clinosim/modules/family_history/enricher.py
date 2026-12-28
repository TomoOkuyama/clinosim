"""Family-history enricher: seeded by person id so the family history is the same across a patient's
encounters and the main simulation random stream is untouched. It sets the family history records
of generated patients.

Seeded by person_id so the family history is identical across a patient's
encounters and the main simulation stream is untouched (AD-16).

See AD-55, AD-56.
"""

from __future__ import annotations

from copy import copy

from clinosim import determinism
from clinosim.modules._shared import get_attr_or_key as _get
from clinosim.modules._shared import set_attr_or_key as _set
from clinosim.modules.family_history.engine import _condition_code, generate_family_history, with_maternal_conditions
from clinosim.seeding import ENRICHER_SEED_OFFSETS, derive_sub_seed
from clinosim.types.family_history import FamilyMemberHistoryRecord


def _maternal_condition_codes(records) -> dict[str, list[str]]:
    """The mother's chronic condition codes at delivery, by newborn patient id
    (``extensions["newborn"]["birth"]["maternal_condition_codes"]`` of the
    birth record), so that every record of the baby states the same maternal
    history (Issue #3689)."""
    out: dict[str, list[str]] = {}
    for rec in records:
        birth = ((_get(rec, "extensions", None) or {}).get("newborn") or {}).get("birth") or {}
        codes = birth.get("maternal_condition_codes")
        patient = _get(rec, "patient")
        pid = _get(patient, "patient_id", "") if patient else ""
        if pid and codes:
            out[pid] = list(codes)
    return out


def enrich_family_history(ctx) -> None:
    """Add a family history to every patient record of the run, seeded by the person id so it is the
    same in every encounter; a newborn also carries the mother's chronic conditions.
    """
    country = _get(_get(ctx, "config"), "country", "US") if _get(ctx, "config") else "US"
    maternal = _maternal_condition_codes(ctx.records)
    # The draws are seeded by person, so records with the same age and conditions have the same history (Issue #5273).
    known: dict[tuple[str, int, tuple[str, ...]], list[FamilyMemberHistoryRecord]] = {}
    for rec in ctx.records:
        patient = _get(rec, "patient")
        pid = _get(patient, "patient_id", "") if patient else ""
        age = int(_get(patient, "age", 0) or 0) if patient else 0
        conditions = _get(patient, "chronic_conditions", []) if patient else []
        key = (pid, age, tuple(_condition_code(c) for c in conditions or []))
        if key in known:
            _set(rec, "family_history", [copy(m) for m in known[key]])
            continue
        rng = determinism.default_rng(
            derive_sub_seed(ctx.master_seed, ENRICHER_SEED_OFFSETS["family_history"], pid or "x")
        )  # noqa: E501
        fams = generate_family_history(age, conditions, country, rng)
        if pid in maternal:
            fams = with_maternal_conditions(fams, maternal[pid])
        known[key] = fams
        _set(rec, "family_history", fams)
