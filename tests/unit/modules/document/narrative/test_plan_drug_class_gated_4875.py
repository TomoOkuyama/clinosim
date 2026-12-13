"""Issue #4875: a plan line that names a drug class as continued is written
only when the patient has an active prescription of that class."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
import yaml

from clinosim.modules.document.narrative.renderers.section_builders.outpatient_soap import build_outpatient_plan
from clinosim.modules.document.narrative.template_generator import TemplateNarrativeGenerator
from clinosim.modules.document.reference_data_loaders import load_document_data_yaml
from tests.unit.modules.document.narrative.test_full_problem_lists_3248 import _conds, _ctx

pytestmark = pytest.mark.unit


def _plan(code: str, drugs: list[str], lang: str = "ja") -> str:
    ctx = _ctx(lang, _conds([code]), visit_dx=code)
    ctx.patient.current_medications = [SimpleNamespace(drug_name=d, drug_id=d.lower()) for d in drugs]
    text, _ = build_outpatient_plan(TemplateNarrativeGenerator(), ctx)
    return text


def test_ckd_without_ras_inhibitor_has_no_ras_line() -> None:
    text = _plan("N18", ["Donepezil", "Sodium_bicarbonate"])
    assert "RAS" not in text
    assert "蛋白制限" in text  # the non-drug guidance stays


def test_ckd_with_arb_keeps_ras_line() -> None:
    assert "RAS 阻害薬継続" in _plan("N18", ["Candesartan"])


def test_heart_failure_names_only_the_classes_taken() -> None:
    text = _plan("I50", ["Furosemide", "Bisoprolol"])
    assert "利尿薬" in text and "β遮断薬" in text and "RAS" not in text
    text = _plan("I50", ["Enalapril"])
    assert "RAS 阻害薬継続" in text and "利尿薬" not in text and "β遮断薬" not in text
    assert "継続" not in _plan("I50", [])


@pytest.mark.parametrize(
    ("code", "claim", "drug"),
    [
        ("I10", "降圧薬継続", "Amlodipine"),
        ("E11", "血糖降下薬継続", "Metformin"),
        ("E78", "スタチン継続", "Atorvastatin"),
        ("I25", "アスピリン", "Aspirin"),
        ("K21", "PPI継続", "Omeprazole"),
    ],
)
def test_every_drug_claim_needs_its_class(code: str, claim: str, drug: str) -> None:
    assert claim in _plan(code, [drug])
    assert "継続" not in _plan(code, [])


def test_registry_plan_text_names_no_drug_class() -> None:
    reg = load_document_data_yaml("chronic_soap_templates.yaml")
    for code, entry in reg.items():
        if code == "metadata":
            continue
        for word in ("継続", "RAS", "β遮断", "スタチン", "アスピリン", "PPI", "降圧薬", "利尿薬"):
            assert word not in entry["plan"]["ja"], (code, word)


def test_plan_medication_classes_exist_in_the_drug_catalog() -> None:
    from clinosim.codes.drugs import all_drug_ids, drug_classes

    known = {c for d in all_drug_ids() for c in drug_classes(d)}
    reg = load_document_data_yaml("chronic_soap_templates.yaml")
    for code, entry in reg.items():
        for pm in entry.get("plan_medications", []) if code != "metadata" else []:
            assert set(pm.get("drug_classes", [])) <= known, (code, pm)
            assert set(pm.get("drugs", [])) <= set(all_drug_ids()), (code, pm)


_DRUG_CLASS_WORDS = (
    "抗凝固薬",
    "スタチン",
    "利尿薬",
    "β遮断薬",
    "インスリン",
    "吸入",
    "ステロイド",
    "RAS",
    "PPI",
    "抗菌薬",
    "SABA",
    "心不全治療薬",
    "{drugs}",
)


def test_discharge_instruction_drug_class_lines_are_gated_on_the_prescription() -> None:
    from pathlib import Path

    import clinosim.modules.document as doc

    raw = yaml.safe_load(
        (Path(doc.__file__).parent / "reference_data" / "clinosim-discharge-instruction.yaml").read_text()
    )
    for disease, entries in raw["disease_specific"].items():
        for key, entry in entries.items():
            if key in ("antithrombotic", "warning_signs") or not isinstance(entry, dict) or "ja" not in entry:
                continue
            if any(w in entry["ja"] for w in _DRUG_CLASS_WORDS):
                assert (entry.get("applies_when") or {}).get("discharge_drugs"), (disease, key, entry["ja"])
