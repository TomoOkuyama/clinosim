---
target: docs/design-guides/determinism-and-rng-spec.md
section: "## 3. Deriving seeds"
section_ja: "## 3. シードを導く"
kind: row
---

## en

| A person's baseline vital signs and the vital lifts of their chronic conditions are drawn from `determinism.default_rng(baseline_vitals_seed(master_seed, person_id))`, not from the activation stream, so a condition added between two yearly profiles does not move the person's resting heart rate, blood pressure or SpO2; every caller of `activate_patient` passes its run seed as `master_seed`; the activation stream still makes (and discards) the draws it made for them, so no other draw of the person moves. | `seeding.baseline_vitals_seed`, `activator.activate_patient` | `tests/unit/modules/patient/test_baseline_vitals_own_seed_4561.py` |

## ja

| 人の基礎バイタルサインと慢性疾患によるバイタルの上乗せは、活性化の乱数列ではなく `determinism.default_rng(baseline_vitals_seed(master_seed, person_id))` から引く。年の間に疾患が増えても、その人の安静時心拍数・血圧・SpO2 は動かない。`activate_patient` を呼ぶ側は、実行の seed を `master_seed` として渡す。活性化の乱数列は、これらのために引いていた乱数を引いて捨て続け、その人の他の乱数は動かない。 | `seeding.baseline_vitals_seed`, `activator.activate_patient` | `tests/unit/modules/patient/test_baseline_vitals_own_seed_4561.py` |
