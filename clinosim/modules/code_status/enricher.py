"""Code-status enricher: assigns the resuscitation status to serious encounters only, seeded by
encounter id so the value is the same within an encounter. It sets the code status in the generated
data.

Code status enricher (AD-55 Base, AD-56 post_records).

Seeded by encounter_id (an enricher sub-seed) so the value is stable within an
encounter. Assigned only to serious encounters.
"""

from __future__ import annotations

from clinosim import determinism
from clinosim.modules._shared import get_attr_or_key as _get
from clinosim.modules._shared import set_attr_or_key as _set
from clinosim.modules.code_status.engine import assign_code_status
from clinosim.seeding import ENRICHER_SEED_OFFSETS, derive_sub_seed


def _qualifies(encounter_type: str, deceased: bool, icu: bool) -> bool:
    if encounter_type == "inpatient":
        return True
    if encounter_type == "emergency":
        return bool(deceased or icu)
    return False


def _intubated(rec) -> bool:
    return any(_get(p, "procedure_type", "") == "intubation" for p in _get(rec, "procedures", []) or [])


def enrich_code_status(ctx) -> None:
    country = _get(_get(ctx, "config"), "country", "US") if _get(ctx, "config") else "US"
    for rec in ctx.records:
        encs = _get(rec, "encounters", []) or []
        enc = encs[0] if encs else None
        etype = _get(enc, "encounter_type", "") if enc else ""
        eid = _get(enc, "encounter_id", "") if enc else ""
        deceased = bool(_get(rec, "deceased", False))
        icu = bool(_get(rec, "icu_transferred", False))
        code = ""
        if eid and _qualifies(etype, deceased, icu):
            patient = _get(rec, "patient")
            age = int(_get(patient, "age", 0) or 0) if patient else 0
            context = "terminal" if deceased else ("icu" if icu else "routine")
            rng = determinism.default_rng(derive_sub_seed(ctx.master_seed, ENRICHER_SEED_OFFSETS["code_status"], eid))
            # Issue #3551: the airway decision made in the stay is kept (declined:
            # a tier that declines intubation; intubated: one that does not).
            airway = "declined" if _get(rec, "airway_declined", False) else ("intubated" if _intubated(rec) else "")
            code = assign_code_status(age, context, country, rng, airway=airway)
        _set(rec, "code_status", code)
