---
target: docs/design-guides/lab-orders-and-results-spec.md
section: "## 2. True values"
section_ja: "## 2. 真値"
kind: row
---

## en

| The baseline creatinine of a person with a staged chronic kidney disease gives an eGFR inside the category of the stage (Issue #5347). The yearly stage comes from the stage ladder; the kidney reserve of that year is derived from it: the reserve whose baseline creatinine (`chronic_creatinine`) has, by the country's equation with the person's age and sex, the eGFR at the person's place inside the category (`ckd.stage_egfr` of `stage_from_labs.yaml`: from a quarter to three quarters of the category width, rising with the reserve that was drawn), or the nearest the reserve can reach. The activation sets it for every record, and a stay that puts a staged N18 on the problem list sets it for itself and for the later records of the year. The stage refresh still restates a stage the eGFR has left for 90 days (a kidney that changed). A problem whose code names a stage itself (a forced scenario's `N18.5`; the simulator's own problem lists carry the bare `N18`) keeps the drawn reserve. The rule draws nothing. | `modules/longitudinal/ckd_stage_reserve.py::renal_reserve_for_ckd_stage`, `profile_for_ckd_stage`; `modules/physiology/engine.py::chronic_creatinine`; callers `modules/patient/activator.py::activate_patient`, `simulator/inpatient.py::_attach_implied_chronic_conditions`, `simulator/helpers.py`; data `modules/longitudinal/reference_data/stage_from_labs.yaml` | `tests/unit/modules/longitudinal/test_ckd_stage_reserve_5347.py` |

## ja

| 病期のついた慢性腎臓病を持つ人の普段のクレアチニンは、その病期の区分に入る eGFR を与える (Issue #5347)。年ごとの病期は病期ラダーが決め、その年の腎予備能は病期から導く。普段のクレアチニン (`chronic_creatinine`) を国の式に年齢・性別とともに入れた eGFR が、区分の中のその人の位置 (`stage_from_labs.yaml` の `ckd.stage_egfr`: 区分の幅の 4 分の 1 から 4 分の 3、引かれた予備能が大きいほど上) になる予備能、届かなければ予備能が届く最も近い値である。活性化が全ての record について設定し、病期のついた N18 を問題リストに加える入院は、その入院と同じ年の以後の record について設定する。eGFR が 90 日にわたって区分を外れた病期 (腎臓が変わった場合) は、これまでどおり病期更新が言い直す。コード自体が病期を表す問題 (強制シナリオの `N18.5`。シミュレータ自身の問題リストは `N18` のみ) は、引かれた予備能のままとする。この規則は乱数を引かない。 | `modules/longitudinal/ckd_stage_reserve.py::renal_reserve_for_ckd_stage`, `profile_for_ckd_stage`; `modules/physiology/engine.py::chronic_creatinine`; callers `modules/patient/activator.py::activate_patient`, `simulator/inpatient.py::_attach_implied_chronic_conditions`, `simulator/helpers.py`; data `modules/longitudinal/reference_data/stage_from_labs.yaml` | `tests/unit/modules/longitudinal/test_ckd_stage_reserve_5347.py` |
