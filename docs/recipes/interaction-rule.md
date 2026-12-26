# Recipe: add an interaction rule

Japanese: [`interaction-rule.ja.md`](interaction-rule.ja.md). Index: [`README.md`](README.md).

**What you add.** One rule in the YAML file of `clinosim/modules/drug_safety/reference_data/` that matches its kind (the table below), with the source it cites, and the test that shows it fires. The schema of every file is in [`clinosim/modules/drug_safety/reference_data/README.md`](../../clinosim/modules/drug_safety/reference_data/README.md); this page does not copy it.

**Worked example.** `fondaparinux-plus-heparin`, a class × class rule (`lhs: anticoagulant.fxa`, `rhs: anticoagulant.heparin`, `severity: major`), added on a throw-away copy of this branch that was not committed, together with the drug of the recipe [add a drug](drug.md) carrying the new class `anticoagulant.fxa`. Its `source` is the Section 7 (Drug Interactions) text of the fondaparinux sodium injection US label read through openFDA (effective 2021-09-10): "Agents that may enhance the risk of hemorrhage should be discontinued prior to initiation of therapy with fondaparinux sodium unless these agents are essential."

## Which file

| The rule says | File | Read by | A test of the kind |
|---|---|---|---|
| Two drugs of these classes are not given together | `contraindications.yaml` | `engine.check_pair`, `check_candidate_against_active` | `tests/unit/modules/drug_safety/test_engine_check_pair.py` |
| A drug class is not given to a patient with a recorded allergy | `allergy_contraindications.yaml` | `engine.check_candidate_against_allergies` | `tests/unit/modules/drug_safety/test_allergy_gate_2924.py` |
| A drug class is not given in a chronic disease state (ICD-10 prefix, optional stage) | `disease_contraindications.yaml` | `engine.check_candidate_against_disease_state` | `tests/unit/modules/drug_safety/test_drug_safety_disease_state_1350.py`, `tests/unit/drug_safety/test_metformin_ckd_contraindication_1769.py` |
| A drug is not prescribed below an age or for a sex | `demographic_gates.yaml` | `demographic.check_demographic_gate` | `tests/unit/modules/drug_safety/test_demographic_gate.py` |
| A home or ordered drug is held for the kidneys (eGFR or creatinine clearance limit of the label) | `renal_medication_rules.yaml` | `admission_holds.py` (admission, discharge and the outpatient re-evaluation) | `tests/unit/simulator/test_renal_hold_by_clearance_4394.py`, `tests/unit/modules/drug_safety/test_hold_sources_owned_4207.py` |
| Scheduled doses are held while a vasopressor or inotrope infusion runs | `vasoactive_hold.yaml` | `vasoactive_hold.py` | `tests/unit/modules/drug_safety/test_vasoactive_hold_model_4209.py`, `tests/unit/simulator/test_vasoactive_hold_3233.py` |
| Drugs are held and an order set is placed at a potassium level | `hyperkalemia_response.yaml` | `hyperkalemia.py` | `tests/unit/drug_safety/test_hyperkalemia_response_2981.py` |

A natural substitute for a skipped drug is a `substitution_hint` of the rule; a new hint needs its pool in `drug_substitution.yaml`. A rule matches by class, so a drug given an existing class inherits every rule of that class: assign a new drug all its classes ([add a drug](drug.md)).

## Files you touch (class × class rule, the worked example)

| # | File | What goes in it | The test that fails if it is missing or wrong |
|---|---|---|---|
| 1 | `clinosim/codes/data/drugs.yaml` | The class on every drug the rule is about (`classes: ["anticoagulant.fxa", "anticoagulant"]` for fondaparinux) | A rule naming a class that no drug has fails at load with `ContraindicationsFile ... drug class 'anticoagulant.fxa' is not a class of any catalog drug`, in every test that loads the table (`tests/unit/modules/drug_safety/test_engine_check_pair.py` among them) |
| 2 | `clinosim/modules/drug_safety/reference_data/contraindications.yaml` | `id` (kebab-case, unique), `lhs`, `rhs`, `severity`, `rationale` (`en`, `ja`), `substitution_hint`, `source`; `exempt`, `keeps`, `yield_stop` only where the schema describes them | A typo, an unknown key or a duplicate id fails at load with the same error type; `check_pair("Fondaparinux", "Heparin")` then returned `major` with rule `fondaparinux-plus-heparin` (and `check_pair("Fondaparinux", "Enoxaparin")` `major`, because enoxaparin is a heparin) |
| 3 | `clinosim/modules/drug_safety/reference_data/drug_substitution.yaml` | Only when `substitution_hint` is a new indication tag | `substitution_hint` of `null` needs none |
| 4 | A new test under `tests/unit/drug_safety/` | `check_pair(a, b).severity == "major"` and the rule id, plus the pair that must stay allowed | None: no existing test fails for a rule that has no test of its own (the full unit suite of the example failed only on the drug's YJ pin of [add a drug](drug.md)), so the test is the author's responsibility |
| 5 | `tests/refactor_corpus/scenarios/<NNN>_<id>.yaml` (a new file; the maintainer assigns the number) | A forced stay in which the rule must act, with `expect:` listing the fired counters of the path: `drug_safety_gate.*` for the gate (`910_vte_doac_stops_home_aspirin.yaml` expects `drug_safety_gate.yield.stopped.doac_plus_aspirin`); see [`docs/development/testing.md`](../development/testing.md), "Refactoring proof" | `python tests/refactor_corpus/run_corpus.py check <counters file>` fails and names the counter that did not fire |

## Order

1. Read the label or guideline the rule rests on; quote the sentence in the `source` or in a comment.
2. Classes on the drugs (step 1), then the rule (step 2), then the hint (step 3).
3. The unit test (step 4), run it, see the rule fire; also the pair that must not.
4. A corpus scenario when a path should fire in a stay (step 5).
5. Cohort check.

## Check

```bash
pytest tests/unit/drug_safety tests/unit/modules/drug_safety tests/unit/modules/test_drug_safety_yaml_models.py tests/unit/codes/test_drug_classes_catalog_2298.py
python scripts/verify_medical_stats.py <cohort_dir> US   # and JP, on a p=1000 cohort of your branch
```

`verify_medical_stats.py` prints `contraindicated_pair_count (major + contraindicated)`: it counts pairs of two different drugs whose requests overlap (a second request for the same drug is not a pair), and it must stay `0` (the gate skips such a pair, so a nonzero count means a prescription got past it). To see why a rule did not act for one patient, run the stay with `clinosim simulate --decision-log drug_safety.gate` and read `decisions.log` ([testing](../development/testing.md), "Why did my rule not fire?"); the fired counters of the corpus are the check that a path ran.

## Sources the rule must cite

The label (US: FDA, through openFDA or DailyMed; JP: the PMDA package insert) or the guideline the author read, with the section and the quoted sentence. A severity that the source does not support is the most common review comment; say in the `rationale` why `contraindicated`, `major`, `moderate` or `minor`.
