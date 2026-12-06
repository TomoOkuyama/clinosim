---
target: docs/design-guides/lab-orders-and-results-spec.md
section: "## 2. True values"
section_ja: "## 2. 真値"
kind: row
---

## en

| A dyslipidemia patient's untreated LDL is the LDL latent of the encounter's year (`locale/shared/longitudinal/labs/ldl_trajectory.yaml`), the value the lipid add-on decisions read; the total cholesterol is the Friedewald sum of it, HDL and TG/5, and the statin and ezetimibe reduction applies after it. Encounter labs and the health checkup read the same latent. A diabetic's HbA1c latent falls the year after an SGLT2 inhibitor (-0.6 %, JARDIANCE label Table 5, difference from placebo on metformin) or basal insulin (-0.5 %, LANTUS label Table 11 Study E, change from baseline) is added by the longitudinal escalation event, and the AR(1) target stays lower by the same amount while the drug is taken (`latent_effect` of the event yaml) (Issue #4550). | `physiology/engine.py` (`lipid_panel`, `ldl_latent_at`, `patient_lipid_panel`); `observation/true_labs.py::patient_true_labs`; `longitudinal/engine.py` (`latent_at`, `_treatment_effects`) | `tests/unit/modules/longitudinal/test_latents_read_4550.py` |

## ja

| 脂質異常症の患者の未治療 LDL は、受診年の LDL latent (`locale/shared/longitudinal/labs/ldl_trajectory.yaml`。脂質の追加薬の判断が読む値) とし、総コレステロールはそれと HDL と TG/5 の Friedewald 和とし、スタチンとエゼチミブの低下はその後に適用する。受診の検査と健診は同じ latent を読む。糖尿病患者の HbA1c latent は、経年の増量 event が SGLT2 阻害薬 (-0.6 %、JARDIANCE 添付文書 Table 5、メトホルミン併用でのプラセボとの差) または基礎インスリン (-0.5 %、LANTUS 添付文書 Table 11 Study E、ベースラインからの変化) を追加した翌年に下がり、服用中は AR(1) の目標も同じだけ低いままとする (event yaml の `latent_effect`) (Issue #4550)。 | `physiology/engine.py` (`lipid_panel`, `ldl_latent_at`, `patient_lipid_panel`)、`observation/true_labs.py::patient_true_labs`、`longitudinal/engine.py` (`latent_at`, `_treatment_effects`) | `tests/unit/modules/longitudinal/test_latents_read_4550.py` |
