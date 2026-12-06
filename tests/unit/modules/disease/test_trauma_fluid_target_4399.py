"""The trauma resuscitation fluid follows permissive hypotension (Issue #4399).

The supportive normal saline of the severe traffic accident and fall-from-height
protocols read "NS wide open, titrate to MAP > 65". The European guideline on
management of major bleeding and coagulopathy following trauma (sixth edition,
Rossaint et al., Crit Care 2023, Recommendation 13) recommends a restricted
volume replacement with a target systolic blood pressure of 80-90 mmHg (mean
arterial pressure 50-60 mmHg) until major bleeding has been stopped without
clinical evidence of brain injury, and a mean arterial pressure >= 80 mmHg in
severe TBI (GCS <= 8). The admission order cannot see the stay's head-injury
state, so the line states both targets.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pytest

import clinosim
from clinosim.datafiles import load_data_yaml
from clinosim.locale.free_text import localize_drug_name
from clinosim.modules.document.narrative._drug_names import administered_drug_label
from clinosim.modules.order.engine import place_admission_orders
from clinosim.modules.order.maintenance_iv_fluid import is_maintenance_iv_fluid
from clinosim.types.encounter import Order, OrderType
from tests.unit.modules.document.narrative.test_jp_no_english_words_3034 import _english_words

pytestmark = pytest.mark.unit

_DISEASES = Path(clinosim.__file__).parent / "modules" / "disease" / "reference_data"
_TRAUMA = ("traffic_accident_severe", "fall_from_height")


def _fluid_order(disease: str, country: str) -> Order:
    protocol = load_data_yaml(_DISEASES / f"{disease}.yaml")
    orders = place_admission_orders(
        protocol, "P1", "E1", datetime(2025, 3, 1, 9), country, np.random.default_rng(0), patient_weight_kg=70.0
    )
    (fluid,) = [o for o in orders if o.order_id.endswith("-ADM-S00") and o.drug_id == "normal_saline"]
    return fluid


@pytest.mark.parametrize("country", ["US", "JP"])
@pytest.mark.parametrize("disease", _TRAUMA)
def test_fluid_line_states_the_guideline_targets(disease: str, country: str) -> None:
    fluid = _fluid_order(disease, country)
    for text in (fluid.display_name, fluid.dose_text_en):
        assert "MAP > 65" not in text
        assert "wide open" not in text.lower()
        assert "80-90 mmHg" in text  # systolic target until bleeding control
        assert "MAP >= 80 mmHg" in text  # severe TBI
    assert "MAP 50-60 mmHg" in fluid.dose_text_en
    assert "GCS <= 8" in fluid.dose_text_en
    assert fluid.drug_id == "normal_saline"
    assert fluid.order_type == OrderType.MEDICATION


@pytest.mark.parametrize("disease", _TRAUMA)
def test_fluid_line_reads_as_japanese(disease: str) -> None:
    fluid = _fluid_order(disease, "JP")
    ja_name = localize_drug_name(fluid.display_name, "ja")
    for text in (ja_name, fluid.dose_text_ja):
        assert "全開" not in text
        assert "収縮期血圧 80-90 mmHg" in text
        assert "重症頭部外傷" in text
        assert "平均動脈圧 80 mmHg 以上" in text
        assert not _english_words(text), text
    assert "平均動脈圧 50-60 mmHg" in fluid.dose_text_ja
    assert "GCS 8 以下" in fluid.dose_text_ja


@pytest.mark.parametrize("disease", _TRAUMA)
def test_administered_fluid_label_reads_as_japanese(disease: str) -> None:
    """The nursing and progress notes list the fluid by its order text without the
    "IV_fluid:" label; that text is one phrase, not a word-by-word substitution."""
    fluid = _fluid_order(disease, "JP")
    label = administered_drug_label({"drug_name": fluid.display_name, "drug_id": fluid.drug_id}, "ja")
    assert label.startswith("生理食塩液 制限輸液 (")
    assert "収縮期血圧 80-90 mmHg" in label and "平均動脈圧 80 mmHg 以上" in label
    assert not _english_words(label), label


@pytest.mark.parametrize("disease", _TRAUMA)
def test_fluid_line_stays_a_titrated_not_a_maintenance_fluid(disease: str) -> None:
    """The titrated resuscitation fluid is not stopped by the maintenance-fluid rule (Issue #3409)."""
    assert not is_maintenance_iv_fluid(_fluid_order(disease, "US"))
