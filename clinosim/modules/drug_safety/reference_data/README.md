# `clinosim/modules/drug_safety/reference_data/`

YAML schemas for the drug_safety module. All five files
(`contraindications.yaml`, `disease_contraindications.yaml`,
`demographic_gates.yaml`, `allergy_contraindications.yaml`,
`drug_substitution.yaml`) are loaded on
first use (cached via `functools.lru_cache`) through
`clinosim.datafiles.load_validated_yaml`, which drops the `metadata`
header and validates the content against an `extra="forbid"` Pydantic
model in [`../_models.py`](../_models.py): `ContraindicationsFile`,
`DiseaseContraindicationsFile`, `DemographicGatesFile`,
`AllergyContraindicationsFile`, `DrugSubstitutionFile`. A typo, an unknown key, a class or drug id
missing from the drug catalog, or a duplicate rule id raises
`pydantic.ValidationError` at load.

## Drug classes

Drug identity, aliases and classes live in the drug catalog
(`clinosim/codes/data/drugs.yaml`, Issue #2298). The classifier resolves a
free-text drug name with `clinosim.codes.drugs.identify_drug` (exact id /
name / alias, then leading words, then the longest catalog name or alias
the text contains, whole-word for ASCII) and its classes with
`drug_classes`, which adds every dotted ancestor (`anticoagulant.vka` →
`anticoagulant`). Adding a drug or a class is a catalog edit.

Class taxonomy conventions:

- `anticoagulant.{vka, doac, heparin}`
- `antiplatelet.{cox_inhibitor, p2y12}`
- `nsaid.{non_selective, preferential_cox2, cox2_selective}` (Aspirin is dual-class,
  belonging to both `antiplatelet.cox_inhibitor` and
  `nsaid.non_selective`)
- `ccb.{dhp, non_dhp}`
- `beta_blocker.{cardioselective, non_selective}`
- `acei` / `arb` / `acei_arb` (union tag on both)
- `potassium_supplement`, `electrolyte_supplement`
- `diuretic.{loop, thiazide, k_sparing}`
- `statin`, `cyp3a4_substrate`, `cyp3a4_inhibitor_strong`
- `xanthine_oxidase_inhibitor`, `thiopurine`, `immunosuppressant`
- `ssri`, `snri`, `maoi`, `antidepressant`, `atypical_antidepressant`,
  `antiparkinsonian`
- `benzodiazepine`, `anxiolytic`, `biguanide`, `lithium`
- `analgesic.non_opioid`, `macrolide`
- `antihypertensive`, `antiarrhythmic.class4`

**Rule of thumb**: assign every class the drug belongs to. Rules are
matched by class, so a drug added to an existing class automatically
inherits every rule targeting that class.

## `contraindications.yaml`

Class × class contraindication rules. Adding a rule = pure YAML edit.

```yaml
rules:
  - id: <kebab-case unique identifier>
    lhs: <catalog class tag>
    rhs: <catalog class tag>
    severity: minor | moderate | major | contraindicated
    rationale:
      en: "<one-sentence clinical justification>"
      ja: "<Japanese translation>"
    substitution_hint: <optional indication tag; null if no substitute>
    source: "<citation: guideline / DDI database / textbook>"
    exempt:                        # optional (Issue #3003): pairs the rule does not apply to
      - lhs: <class of the drug on the lhs side>
        rhs: <class of the drug on the rhs side>
        source: "<citation>"
    keeps: <lhs or rhs class>      # optional (Issues #3923, #4249): the side every path keeps; the other side leaves
    yield_stop:                    # optional (Issue #4249, needs keeps): the in-stay stop of the leaving drug
      intent: <order_intent phrase key>   # the stop marker's intent ({day}, {drug} = the started drug)
      reason: <safety_text phrase key>    # the reason in the safety log ({drug})

discharge_reconciliation_rules: [<rule id>, ...]   # rules the discharge Rx reconciles (Issue #2713)
discharge_reconciliation_keeps_taken: [<rule id>, ...]   # reconciled rules that keep the agent the patient takes (Issue #4284)

triple_therapy_after_acs:          # antithrombotic plan: anticoagulant + DAPT after ACS
  aspirin_days: <int >= 1>
  p2y12_with_oac: <catalog drug id>
  p2y12_dose: "<dose string>"              # discharge item dose
  p2y12_order_dose: "<dose string>"        # in-stay order (Issue #3234)
  p2y12_order_frequency: "<frequency>"
  replaces_rules: [<rule id>, ...]         # anticoagulant + antiplatelet rules the plan answers
  rationale: {en: "...", ja: "..."}        # caution note / skip-log rationale
```

`discharge_reconciliation_rules` must name rule ids defined in
`rules` (read by `discharge_reconciliation_rules()`);
a rule's `keeps` must be one of its two (different) sides (read by
`rule_keeps()`; `discharge_reconciliation_keeps()` is its reconciled rules,
the former top-level `discharge_reconciliation_keeps` map); a reconciled rule
without `keeps` keeps the earlier item, one with `keeps` keeps that class
(`anticoagulant-plus-nsaid` keeps the anticoagulant). Issue #4249: the same
`keeps` decides a day-loop start: the running drug of the other side is
stopped (`drugs_yielding_to`, the `yield_stop` phrases) instead of the start
being skipped;
Issue #4284: `discharge_reconciliation_keeps_taken` must name rules of
`discharge_reconciliation_rules` (read by
`discharge_reconciliation_keeps_taken()`); for such a rule (`doac-plus-doac`)
the discharge prescription keeps the drug that is a current home medication,
whichever came first, and leaves the other off (logged even when never given);
when neither or both are taken, the earlier item is kept;
`triple_therapy_after_acs` is read by `triple_therapy_after_acs_plan()`;
its `replaces_rules` must name rule ids too. Issue #3234: in-stay, a
protocol with `acs_antithrombotic_plan: true` applies the plan when every
blocking verdict of an antiplatelet order is one of `replaces_rules`
(`acs_plan_action`).

Matching:
- **Order-independent**: `check_pair(A, B) == check_pair(B, A)`.
- **Multi-rule hits**: highest-severity rule wins.
- **Exemptions**: a pair matching one of the rule's `exempt` entries
  (oriented like `lhs` / `rhs`) does not trigger it — e.g. heparin with
  antiplatelet aspirin under `anticoagulant-plus-nsaid`.

`substitution_hint` names an indication tag that `suggest_alternative`
uses as a prior when picking a replacement drug from
`drug_substitution.yaml` or from the disease YAML `alternative_*`
blocks.

Severity → default action (`allowed` is the verdict when no rule
matches; a rule cannot assert it):
| severity          | default_action    | narrative surface           |
|-------------------|-------------------|-----------------------------|
| `allowed`         | `emit`            | —                           |
| `minor`           | `emit`            | —                           |
| `moderate`        | `emit_with_note`  | MR.note caution attached    |
| `major`           | `skip`            | substitute + skip log entry |
| `contraindicated` | `skip`            | substitute + skip log entry |

## `disease_contraindications.yaml`

Drug class × chronic-disease-state rules, consumed by
`check_candidate_against_disease_state`.

```yaml
rules:
  - id: <kebab-case unique identifier>
    drug_class: <catalog class tag (codes/data/drugs.yaml)>
    disease_predicate:
      icd_prefix: [<ICD-10 prefixes>]      # required, non-empty
      stage_in: [<stage strings>]          # optional (Issue #1769); entry must carry a matching stage
    severity: minor | moderate | major | contraindicated
    substitution_hint: <optional indication tag>
    exclude_classes: [<catalog class>]   # optional (Issue #3234): the rule does not fire on these
    condition: {en: "...", ja: "..."}    # required (Issue #3283): the condition, named in the skip record and notes
    rationale:
      en: "..."
      ja: "..."
    source: "..."
```

`active_conditions` entries are bare ICD strings or `(code, stage)`
tuples. Every matching rule is returned (one `SafetyVerdict` each);
callers pick the highest severity.

## `demographic_gates.yaml`

Age / sex "prescribe at all?" rules, consumed by
`demographic.check_demographic_gate`.

```yaml
rules:
  - id: <kebab-case unique identifier>
    drug_names: [<case-insensitive substring aliases — EN / JA / brand>]
    min_age: <int >= 0>            # optional — patient must be >= this
    sex: male | female             # optional
    exception_indications: [<ICD-10 prefixes>]   # optional bypass
    severity: minor | moderate | major | contraindicated
    rationale:
      en: "..."
      ja: "..."
    references: "<citation>"
```

A rule must gate at least one of `min_age` / `sex`; there is no upper
age gate.

When several rules fire, the highest-severity verdict wins (ties: first
rule).

## `allergy_contraindications.yaml`

Drug class × recorded-allergy rules (Issue #2924), read by
`engine.check_candidate_against_allergies`.

```yaml
rules:
  - id: <kebab-case unique identifier>
    allergen_code: "<SNOMED code of a medication allergen in modules/allergy/reference_data/allergens.yaml>"
    drug_classes: [<catalog class tag>, ...]     # the candidate belongs to one of these
    exclude_classes: [<catalog class tag>, ...]  # optional: and to none of these
    severity: minor | moderate | major | contraindicated
    rationale: {en: "...", ja: "..."}
    substitution_hint: <optional indication tag for suggest_alternative>
    source: "<citation>"
```

A rule fires when the patient has an active allergy record (clinical
status `active`, not refuted, not the "No known allergy" assertion) to
`allergen_code`. `contraindicated` / `major` drop the drug (logged on
`safety_skip_log`, substituted when `suggest_alternative` finds an
alternative for `substitution_hint`); `moderate` / `minor` keep it with a
caution note. Cross-reactive classes that current evidence treats as low
risk (cephalosporins in penicillin allergy, selective COX-2 inhibitors in
aspirin allergy, sulfonamide non-antibiotics in sulfonamide antibiotic
allergy) are `moderate`.

## `drug_substitution.yaml`

Generic indication → alternative drug pool. Consulted after
disease-YAML `alternative_*` blocks (via `_indication_tag`) and before
returning `None`.

```yaml
indications:
  <indication_tag>:
    description: "<one-line explanation>"
    not_for_classes: [<catalog class>]   # optional (Issue #3234): no alternative for a candidate of these classes
    alternatives:
      - drug_id: <id in clinosim/codes/data/drugs.yaml>   # display (en + ja) resolved via the catalog
        default_dose: "<neutral dose string>"
        default_route: "<PO | IV | SC | INH>"
        default_frequency: "<daily | bid | tid | qid | prn | q6h_prn>"
```

`suggest_alternative` iterates the `alternatives` list in order and
re-checks each candidate against the caller's active meds via
`check_candidate_against_active` (pairwise `check_pair`). The first conflict-free entry wins.

## `hyperkalemia_response.yaml`

Inpatient response to a potassium result (Issue #2981), read by
`clinosim.modules.drug_safety.hyperkalemia` and validated by
`HyperkalemiaResponseFile`:

- `treat_threshold_mmol_l` — potassium (mmol/L) at or above which drugs
  are held and the order set is placed (6.0).
- `hold_classes` — catalog classes whose doses are held from the result to
  discharge (`acei`, `arb`, `diuretic.k_sparing`).
- `hold_while_high_classes` — catalog classes whose doses are held only
  while the latest potassium before the dose is at or above the threshold
  (`cardiac_glycoside`, Issue #3232), and each such dose states the latest
  potassium resulted before it. A `hold_classes` dose states the potassium
  that started the hold (Issue #4764).
- `potassium_raising_hold` — `classes` (catalog classes of drugs that raise
  potassium: `trimethoprim`, i.e. co-trimoxazole) and
  `hold_at_or_above_mmol_l` (5.5, below the treatment threshold): such a drug
  is left off a discharge prescription or an outpatient renewal while the
  last potassium is at or above the level (Issue #5262).
- `treatment.<US|JP>` — one-time orders: `drug_id` (catalog), `dose` (the
  parseable order dose, e.g. `1 g IV`) and `dose_text.{en,ja}` (the
  localised instruction); `ongoing: true` (the binder) repeats the entry
  on consecutive days at or above the threshold. The dextrose given with
  the insulin is its own entry (`dextrose_50`, 50 mL IV; Issue #3232).

## `vasoactive_hold.yaml`

The vasopressor / inotrope dose hold (Issues #3233, #4209), read by `clinosim.modules.drug_safety.vasoactive_hold` and validated by `VasoactiveHoldRules`:

- `trigger_classes` — catalog classes whose continuous infusion starts the hold (`inotrope`, `vasopressor`).
- `held_classes` — catalog classes whose scheduled doses are held while one runs (`antihypertensive`, `beta_blocker`, `diuretic`, `nitrate`).
- `reason` — a key of `locale/shared/medication_hold_reasons.yaml`, which gives its English and Japanese display.

## `low_sodium_hold.yaml`

The low-sodium hold of the inpatient medication administration record (Issue #5346).

| Key | Meaning |
|---|---|
| `lab` | Lab catalog name of the sodium (`Na`). |
| `hold_below_mmol_l` | A dose is held while the latest sodium resulted before it is below this (mmol/L). A modelling choice: the labels name no value. |
| `classes` | Drug classes held (`diuretic.thiazide`). An unknown class stops loading. |

## `renal_medication_rules.yaml`

The renal drug list of the admission and discharge holds (Issues #2296, #3641; moved from `clinosim/simulator/reference_data/` unchanged in Issue #4207), read by `clinosim.modules.drug_safety.admission_holds` and validated by `RenalMedicationRules`:

- `renal_drugs` — the drugs (catalog id or name) the list covers; each has a rule in one of the keys below (Issue #4623: the former `hold` / `reduce` category decided nothing and is dropped; a continued home drug the label does not hold is ordered at the home dose, or at its band's dose, Issues #4307, #4432). Whether a listed drug is held for renal function at admission, at discharge (`simulator/discharge_rx.py::renal_hold_drugs`) and at the outpatient visit that re-evaluates a renal hold is decided by the three keys below with the patient's eGFR or clearance at the decision (`admission_holds.has_renal_list_hold`, Issues #4394, #4548); a drug and country in none is not held for renal function, and no CKD diagnosis code or unitless renal state is read.
- `admission_hold_reason` — the reason logged for a held drug, a key of `locale/shared/medication_hold_reasons.yaml`.
- `withhold_max_egfr` — drug → country (`US` / `JP`) → the label's eGFR limit (mL/min/1.73 m2) for a label stated in eGFR (metformin): the drug is held when the eGFR of the decision's creatinine by the country's equation, rounded, is at or below it ("below 30" is 29). Each value has its label quoted in the comments (Issue #4548).
- `withhold_max_crcl` — drug → country (`US` / `JP`) → the label's creatinine-clearance limit (mL/min): the drug is held when the Cockcroft-Gault clearance of the decision, rounded, is at or below it ("below 30 mL/min" is 29). Each value has its label quoted in the comments (Issue #4394).
- `severe_renal_impairment` — `drugs`: country → the drugs whose label contraindicates them, or does not recommend them, in severe or advanced renal impairment without naming a value; `max_crcl`: country → the clearance read as severe renal impairment (US: FDA renal impairment guidance, Table 1, below 30 mL/min; JP: the same value, flagged needs-source in the file). A drug and country may be in one of the three keys only; without a value (no creatinine, weight or covering equation) a drug is not held (Issue #4548).

## Adding a new rule

The files to touch for each kind of rule, the worked example with the test that fails for each skipped step, and the check are in the recipe [`docs/recipes/interaction-rule.md`](../../../../docs/recipes/interaction-rule.md) (a drug that needs a new class: [`docs/recipes/drug.md`](../../../../docs/recipes/drug.md)). The schema of every file is the section above.

Japanese counterpart: [`README.ja.md`](README.ja.md).
