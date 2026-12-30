"""The lab-result generation pipeline of the inpatient simulator: it decides which lab tests are ordered on each
hospital day and generates their results from the patient's state.

The output is the stay's lab orders and results in the CIF.

Extracted from ``_run_daily_loop`` in ``clinosim/simulator/inpatient.py`` —
the two-pass lab-result generation (~117 LOC in the caller) that turns
placed lab orders into ``OrderResult`` records with per-analyte
noise / hemolysis / specimen-rejection modeling.

Pass 1 — scalar + non-panel orders. Each order is one specimen;
pre-analytical issues fire per order.

Pass 2 — panel children. A panel is ONE specimen, so specimen rejection
fires at most once per parent and cancels every child. Per-child
hemolysis is still drawn per child.

RNG contract: every draw comes from the ``rng`` the caller passes (the stay's
stream). Pass 1 runs before Pass 2, and orders are visited in list order, so the
same options give the same results.

The pipeline MUTATES ``orders`` in place (assigning ``order.result`` /
``order.status``) and APPENDS the produced ``OrderResult`` records to a
returned list. Callers extend their own ``all_lab_results`` list from
that return value.

Background: see Issue #552 for the discussion behind this module.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import numpy as np

from clinosim.countries import country_code
from clinosim.modules.observation.engine import (
    BASELINE_LAB_NORMALS,
    canonical_lab_name,
    clamp_to_physiologic_limits,
    determine_flag,
    generate_lab_result,
    get_lab_unit,
)
from clinosim.modules.observation.pre_analytical import (
    HEMOLYSIS_LIFT_RANGE,
    HEMOLYSIS_PRONE_LABS,
    HEMOLYSIS_RATE,
    SPECIMEN_REJECTION_RATE,
)
from clinosim.modules.observation.true_labs import relate_egfr_to_creatinine
from clinosim.modules.order.engine import calculate_result_time_from_state
from clinosim.modules.staff.engine import FALLBACK_TECH_ID, StaffRoster, assign_staff
from clinosim.types.encounter import Order, OrderResult, OrderStatus
from clinosim.types.patient import PatientProfile

TYPE_AND_SCREEN = "Type_and_screen"  # Issue #2587


def _is_collected_in_ed(order: Order, ed_window: tuple[datetime, datetime] | None) -> bool:
    """Whether the order's specimen was collected in the ED window ``[start, end)``.

    The window is half-open like the one that files a result with the ED bridge
    Encounter in FHIR, so an order at the admission time is a ward order.
    """
    return ed_window is not None and ed_window[0] <= order.ordered_datetime < ed_window[1]


def _run_lab_result_pipeline(
    all_orders: list[Order],
    panel_children_by_parent: dict[str, list[Order]],
    panel_child_ids: set[str],
    true_labs: dict[str, float],
    patient: PatientProfile,
    country_key: str,
    roster: StaffRoster,
    hospital_state: Any,
    hospital_ops: dict | None,
    rng: np.random.Generator,
    medications: list | None = None,
    ed_window: tuple[datetime, datetime] | None = None,
    indication: str | None = None,
) -> list[OrderResult]:
    """Run Pass 1 (scalar / non-panel orders) + Pass 2 (panel children) and
    return the ``OrderResult`` records produced.

    Mutates:
      * ``all_orders[i].status`` / ``all_orders[i].result`` for lab orders.
      * ``panel_children_by_parent[parent_id][i].status`` /
        ``.result`` for panel children.

    ``rng`` is the stay's stream: specimen rejection, hemolysis, noise and the
    technician all draw from it.

    ``medications`` is the in-effect list from
    ``observation.engine.medications_in_effect`` (the medications acting on
    lab values that day; that function owns the rule, Issue #2293); results are
    flagged against it. Defaults to the home medications.

    ``ed_window`` is ``[ED arrival, admission)`` of a stay admitted through the
    ED (None otherwise): an order collected inside it is resulted as an ED
    specimen, not deferred to the morning run (Issue #4099).

    ``indication`` is the indication the patient is anticoagulated for
    (``observation.engine.anticoagulation_indication``); it chooses the
    therapeutic range row a result is judged by (Issue #4372).

    Returns:
      Flat list of ``OrderResult`` records, in the exact order they were
      produced by the two passes. Caller extends its own ``all_lab_results``
      list from this return value so downstream serialisers see the same
      order they did before the extraction.
    """
    produced: list[OrderResult] = []
    if medications is None:
        medications = patient.current_medications
    # Issue #2661: an analyte the physiology does not model (TSH, tumour
    # markers, drug levels) is resulted around its reference normal, as the ED
    # and outpatient paths already do, instead of staying unresulted.
    true_labs = {**BASELINE_LAB_NORMALS, **true_labs}

    # === Pass 1: scalar + non-panel orders. Each individual lab order is one
    # specimen: specimen rejection, hemolysis, technician assignment and noise
    # are drawn per order. Panel children are skipped here; they are resulted
    # in Pass 2.
    for order in all_orders:
        if order.order_id in panel_child_ids:
            continue
        canon = canonical_lab_name(order.display_name)
        if order.order_type.value == "lab" and order.status == OrderStatus.PLACED and canon == TYPE_AND_SCREEN:
            # Issue #2587: a type and screen reports the ABO / RhD typing (the
            # patient's blood group) and an antibody screen (negative); the
            # FHIR output emits them on this order.
            if rng.random() < SPECIMEN_REJECTION_RATE:
                order.status = OrderStatus.CANCELLED
                continue
            order.result = OrderResult(
                result_datetime=calculate_result_time_from_state(
                    order, hospital_state, hospital_ops or {}, rng, ed_collected=_is_collected_in_ed(order, ed_window)
                ),
                performed_by=assign_staff("lab_result", "", roster, rng).get("performing_technician", FALLBACK_TECH_ID),
                lab_name=canon,
                value=f"{patient.blood_type}{patient.rh_factor}; antibody screen negative",
            )
            order.status = OrderStatus.RESULTED
            produced.append(order.result)
            continue
        if order.order_type.value == "lab" and order.status == OrderStatus.PLACED and canon in true_labs:
            # Pre-analytical issues (constants in observation/pre_analytical.py):
            # ~2% specimen rejection, ~3% hemolysis on K/LDH.
            if rng.random() < SPECIMEN_REJECTION_RATE:
                order.status = OrderStatus.CANCELLED
                continue  # specimen lost/rejected
            if canon in HEMOLYSIS_PRONE_LABS and rng.random() < HEMOLYSIS_RATE:
                # Hemolyzed sample → falsely elevated K/LDH, flagged.
                # Issue #735: clamp to PHYSIOLOGIC_LIMITS so the falsely-lifted
                # value stays within a survivable band (e.g. K ≤ 8.5 mmol/L,
                # matching real clinical lab behavior of rejecting samples that
                # would report life-incompatible K).
                result_time = calculate_result_time_from_state(
                    order, hospital_state, hospital_ops or {}, rng, ed_collected=_is_collected_in_ed(order, ed_window)
                )
                hemolyzed_val = true_labs[canon] * float(rng.uniform(*HEMOLYSIS_LIFT_RANGE))
                hemolyzed_val = clamp_to_physiologic_limits(canon, hemolyzed_val)
                lab_tech = assign_staff("lab_result", "", roster, rng).get("performing_technician", FALLBACK_TECH_ID)
                order.result = OrderResult(
                    result_datetime=result_time,
                    performed_by=lab_tech,
                    lab_name=canon,
                    value=round(hemolyzed_val, 1),
                    unit=get_lab_unit(canon),
                    flag="H*",
                )
                order.status = OrderStatus.RESULTED
                produced.append(order.result)
                continue

            result_time = calculate_result_time_from_state(
                order, hospital_state, hospital_ops or {}, rng, ed_collected=_is_collected_in_ed(order, ed_window)
            )
            observed = generate_lab_result(canon, true_labs[canon], rng, serial=True)
            flag = determine_flag(
                canon,
                observed,
                sex=patient.sex,
                country=country_code(country_key),
                medications=medications,
                age=patient.age,
                indication=indication,
            )
            lab_tech = assign_staff("lab_result", "", roster, rng).get("performing_technician", FALLBACK_TECH_ID)
            order.result = OrderResult(
                result_datetime=result_time,
                performed_by=lab_tech,
                lab_name=canon,
                value=observed,
                unit=get_lab_unit(canon),
                flag=flag,
            )
            order.status = OrderStatus.RESULTED
            produced.append(order.result)

    # === Pass 2: panel children, one specimen per parent.
    # Clinical model: a panel order is **one specimen**, so specimen-rejection
    # fires at most once per parent and cancels every child of that parent.
    # Per-analyte hemolysis is drawn after specimen acceptance. Components not
    # present in true_labs (e.g. BMP Cl/Ca until derive_lab_values produces them)
    # are silently skipped — the child stays PLACED with no result, matching
    # the existing behaviour for any individual order that engine cannot result.
    for children in panel_children_by_parent.values():
        if rng.random() < SPECIMEN_REJECTION_RATE:
            for child in children:
                child.status = OrderStatus.CANCELLED
            continue
        for child in children:
            canon = canonical_lab_name(child.display_name)
            if canon not in true_labs:
                continue  # silently dropped; status stays PLACED
            result_time = calculate_result_time_from_state(
                child,
                hospital_state,
                hospital_ops or {},
                rng,
                ed_collected=_is_collected_in_ed(child, ed_window),
            )
            lab_tech = assign_staff(
                "lab_result",
                "",
                roster,
                rng,
            ).get("performing_technician", FALLBACK_TECH_ID)
            if canon in HEMOLYSIS_PRONE_LABS and rng.random() < HEMOLYSIS_RATE:
                # Issue #735: same PHYSIOLOGIC_LIMITS clamp as Pass 1 above.
                hemolyzed_val = true_labs[canon] * float(rng.uniform(*HEMOLYSIS_LIFT_RANGE))
                hemolyzed_val = clamp_to_physiologic_limits(canon, hemolyzed_val)
                child.result = OrderResult(
                    result_datetime=result_time,
                    performed_by=lab_tech,
                    lab_name=canon,
                    value=round(hemolyzed_val, 1),
                    unit=get_lab_unit(canon),
                    flag="H*",
                )
            else:
                observed = generate_lab_result(canon, true_labs[canon], rng, serial=True)
                flag = determine_flag(
                    canon,
                    observed,
                    sex=patient.sex,
                    country=country_code(country_key),
                    medications=medications,
                    age=patient.age,
                    indication=indication,
                )
                child.result = OrderResult(
                    result_datetime=result_time,
                    performed_by=lab_tech,
                    lab_name=canon,
                    value=observed,
                    unit=get_lab_unit(canon),
                    flag=flag,
                )
            child.status = OrderStatus.RESULTED
            produced.append(child.result)

    # Issue #3019: an eGFR is the equation on the creatinine drawn with it.
    resulted = [o for o in all_orders if o.order_id not in panel_child_ids] + [
        c for children in panel_children_by_parent.values() for c in children
    ]
    dropped = {id(r) for r in relate_egfr_to_creatinine(resulted, patient, country_key)}
    return [r for r in produced if id(r) not in dropped]
