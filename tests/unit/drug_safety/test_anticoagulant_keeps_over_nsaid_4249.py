"""Issue #4249: one resolution of the anticoagulant + NSAID pair, and no
alternative that repeats a running drug.

The ``anticoagulant-plus-nsaid`` rule states the class it keeps (``keeps``):
the anticoagulant stays and the NSAID is the drug that leaves. The discharge
reconciliation, the complication treatment and the day-loop starts all read
that one statement. ``suggest_alternative`` used to offer acetaminophen while
scheduled acetaminophen ran, so the same drug ran twice; a drug already
running is now never an alternative.
"""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import pytest

from clinosim.codes.drugs import drug_classes
from clinosim.locale.i18n import t
from clinosim.modules import drug_safety
from clinosim.modules.clinical_course.complication_actions import load_complication_action_rules
from clinosim.modules.order.route import determine_route

pytestmark = pytest.mark.unit

_HEPARIN = "Heparin 80U/kg bolus then 18U/kg/h"


def test_the_rule_names_the_class_it_keeps() -> None:
    assert drug_safety.rule_keeps()["anticoagulant-plus-nsaid"] == "anticoagulant"
    # The discharge reconciliation reads the same statement (Issue #3923).
    assert drug_safety.discharge_reconciliation_keeps() == {"anticoagulant-plus-nsaid": "anticoagulant"}


def test_the_running_nsaid_yields_to_a_started_anticoagulant() -> None:
    [(name, verdict)] = drug_safety.drugs_yielding_to(_HEPARIN, ["Acetaminophen", "Loxoprofen 60mg PO TID"])
    assert name == "Loxoprofen 60mg PO TID"
    assert verdict.rule_id == "anticoagulant-plus-nsaid"


@pytest.mark.parametrize(
    ("candidate", "active"),
    [
        # The NSAID is not the kept side: it is the order that is avoided.
        ("Loxoprofen", ["Heparin"]),
        # Low-dose aspirin beside heparin is exempt from the rule (Issue #3003).
        (_HEPARIN, ["Aspirin 100mg PO daily"]),
        # Two heparins: the rule has no kept side.
        (_HEPARIN, ["Enoxaparin 40mg SC daily"]),
        # A stopped drug's marker is not a running drug.
        (_HEPARIN, ["DISCONTINUE: Loxoprofen"]),
    ],
)
def test_nothing_yields_without_a_kept_side(candidate: str, active: list[str]) -> None:
    assert drug_safety.drugs_yielding_to(candidate, active) == []


def test_the_stop_is_stated_with_its_reason() -> None:
    [(_, verdict)] = drug_safety.drugs_yielding_to(_HEPARIN, ["Loxoprofen"])
    at = datetime(2026, 6, 20, 19, 0)
    entry = drug_safety.yield_stop_entry(
        verdict,
        encounter_id="E1",
        stopped="Loxoprofen",
        kept="Heparin",
        at=at,
        hospital_day=3,
    )
    assert (entry.event_type, entry.candidate_drug, entry.candidate_drug_ja) == (
        "switch",
        "Loxoprofen",
        "ロキソプロフェン",
    )
    assert entry.stopped_on_day == 3 and entry.timestamp == at.isoformat()
    assert entry.substituted_with is None
    assert entry.verdict.rule_id == "anticoagulant-plus-nsaid"
    assert "Heparin" in entry.active_conflict and "ヘパリン" in entry.active_conflict_ja
    intent = drug_safety.yield_stop_intent("anticoagulant-plus-nsaid")
    assert "NSAID" in t(f"order_intent.{intent}", "en", day=2, drug="Heparin")
    assert "第2病日" in t(f"order_intent.{intent}", "ja", day=2, drug="ヘパリン")


def test_the_complication_stop_action_is_the_rules_leaving_side() -> None:
    """The complication treatment stops the NSAID before it gates the anticoagulant
    (Issue #3960); its stop action must stop exactly the side the rule lets go."""
    rules = load_complication_action_rules()
    spec = rules.treatment_actions["start_anticoagulation"]
    stop = rules.stop_actions[spec.stops_interacting or ""]
    kept = drug_safety.rule_keeps()["anticoagulant-plus-nsaid"]
    assert spec.drug_class == kept
    assert tuple(stop.classes) == ("nsaid",)
    # The spared class is the one the rule exempts beside every anticoagulant.
    assert drug_safety.drugs_yielding_to(_HEPARIN, ["Aspirin"]) == []
    # Issue #4296: aspirin leaves beside a DOAC by the antiplatelet rule, not as an NSAID.
    assert [v.rule_id for _, v in drug_safety.drugs_yielding_to("Edoxaban", ["Aspirin"])] == ["doac-plus-aspirin"]
    assert "antiplatelet" in stop.spared_classes


def test_every_day_loop_anticoagulant_start_is_a_therapeutic_dose() -> None:
    """The kept side is the anticoagulant a day-loop path starts. Those starts are
    therapeutic courses; a subcutaneous fixed (prophylactic) dose is never one of
    them, so a stop of the analgesic for a prophylactic dose cannot happen there."""
    from pathlib import Path

    from clinosim.datafiles import load_data_yaml

    root = Path(__file__).resolve().parents[3] / "clinosim" / "modules" / "disease" / "reference_data"
    seen = 0
    for path in sorted(root.glob("*.yaml")):
        data = load_data_yaml(path)
        entries: list[dict] = []
        for arch in (data.get("course_archetypes") or {}).values():
            for mods in ((arch or {}).get("treatment_modifications") or {}).values():
                for by_country in ((mods or {}).get("start") or {}).values() if isinstance(mods, dict) else ():
                    entries.extend(e for e in by_country or [] if isinstance(e, dict))
        for by_country in ((data.get("drugs") or {}).get("escalation") or {}).values():
            entries.extend(
                e for e in (by_country if isinstance(by_country, list) else [by_country]) if isinstance(e, dict)
            )
        for entry in entries:
            ref = str(entry.get("drug_id") or entry.get("drug_name") or "")
            if "anticoagulant" not in {c.split(".")[0] for c in drug_classes(ref)}:
                continue
            seen += 1
            dose = f"{entry.get('dose', '')} {entry.get('route', '')}".upper()
            assert " SC" not in f" {dose}" or "/KG" in dose, f"{path.stem}: prophylactic-looking start {entry}"
            # A heparin started (not a rate change of the running one) names its
            # parenteral route; the oral default would chart it as a tablet.
            if "anticoagulant.heparin" in drug_classes(ref) and not entry.get("adjusts_active"):
                assert determine_route(f"{ref} {entry.get('dose', '')}", "") != "PO", f"{path.stem}: {entry}"
    assert seen, "no day-loop anticoagulant start found: the guard reads the wrong keys"


def test_an_alternative_is_never_a_running_drug() -> None:
    """Issue #4249: acetaminophen PRN was ordered beside scheduled acetaminophen."""
    alt = drug_safety.suggest_alternative("Loxoprofen", "pain_management", active_meds=["Heparin"], country="japan")
    assert alt is not None and alt.drug == "Acetaminophen"
    for running in ("Acetaminophen", "Acetaminophen 500mg PO q6h (max 4g/day)", "アセトアミノフェン"):
        assert (
            drug_safety.suggest_alternative(
                "Loxoprofen", "pain_management", active_meds=["Heparin", running], country="japan"
            )
            is None
        ), running


def test_a_stop_marker_does_not_rule_an_alternative_out() -> None:
    alt = drug_safety.suggest_alternative(
        "Loxoprofen", "pain_management", active_meds=["Heparin", "DISCONTINUE: Acetaminophen"], country="japan"
    )
    assert alt is not None and alt.drug == "Acetaminophen"


def test_a_disease_alternative_already_running_is_skipped() -> None:
    protocol = SimpleNamespace(
        disease_id="fixture",
        drugs={
            "alternative_penicillin_allergy": {
                "_indication_tag": "antimicrobial_penicillin_class",
                "us": [{"drug_id": "levofloxacin", "dose": "750mg IV daily"}],
            }
        },
    )
    kwargs = {"disease_ctx": protocol, "country": "us"}
    alt = drug_safety.suggest_alternative("Ampicillin/Sulbactam 3g IV", "antimicrobial_penicillin_class", **kwargs)
    assert alt is not None and alt.drug == "Levofloxacin"
    alt = drug_safety.suggest_alternative(
        "Ampicillin/Sulbactam 3g IV", "antimicrobial_penicillin_class", active_meds=["Levofloxacin 750mg IV"], **kwargs
    )
    assert alt is None or alt.drug != "Levofloxacin"
