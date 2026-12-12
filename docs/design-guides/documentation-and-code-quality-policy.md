# Documentation + Code-Quality Policy

**Status**: Active
**Applies to**: every contributor (human and automated) submitting changes to
this repository, on every pull request.
**Enforcement**: reviewers check compliance during PR review; some rules
(dead-code baseline in §6, signed-off commits in §7) are also enforced by CI.

This document is the single source of truth for how documentation is
written and how source-code quality is maintained in this project. It is
referenced from [`AGENTS.md`](../../AGENTS.md) (for automated agents),
[`CONTRIBUTING.md`](../../CONTRIBUTING.md) (for human contributors), and the
top-level READMEs.

The policy was ratified as part of the campaign designed in
[`docs/superpowers/specs/2026-08-09-doc-code-quality-campaign-design.md`](../superpowers/specs/2026-08-09-doc-code-quality-campaign-design.md).

---

## Contents

1. [Documentation language](#1-documentation-language)
2. [Cross-document linking (language consistency)](#2-cross-document-linking-language-consistency)
3. [Self-contained OSS quality](#3-self-contained-oss-quality)
4. [Source-code comment language](#4-source-code-comment-language)
5. [Constants and configuration](#5-constants-and-configuration)
6. [Dead-code hygiene](#6-dead-code-hygiene)
7. [Contributing workflow](#7-contributing-workflow)
8. [How to change this policy](#8-how-to-change-this-policy)

---

## 1. Documentation language

Every part of the project's documentation is either English or Japanese, and
the language of a file is identified by its filename suffix.

| File location                                        | Language                              | Required                                                    |
|------------------------------------------------------|---------------------------------------|-------------------------------------------------------------|
| Root `README.md`                                     | English                               | Yes                                                         |
| Root `README.ja.md`                                  | Japanese                              | Yes                                                         |
| Every package/module directory `README.md`           | English                               | Yes                                                         |
| Every package/module directory `README.ja.md`        | Japanese                              | Yes                                                         |
| `docs/**/*.md` (canonical English documents)         | English                               | Yes                                                         |
| `docs/**/*.ja.md` (Japanese mirror documents)        | Japanese                              | When the English document is user-facing or contributor-facing (not a purely internal design note) |

**Filename convention**: the default (unsuffixed) filename is always English.
Japanese counterparts use the `<name>.ja.md` suffix — for example
`README.ja.md`, `installation.ja.md`. No other language-mixing suffix
conventions are introduced.

**Rule**: whenever a new user-facing or contributor-facing documentation
file is added in English, a Japanese counterpart is added in the same
directory using the `.ja.md` suffix. Whenever the English file is updated,
the Japanese file is updated in the same PR (or a follow-up Issue is filed
and linked in the PR description).

---

## 2. Cross-document linking (language consistency)

- Links inside an **English** document point to **English** documents.
- Links inside a **Japanese** document point to **Japanese** documents.
- If the target document only exists in one language, the link may point to
  the other language, but the link text must include a language marker
  (e.g. `[foo (English)](foo.md)` inside a Japanese document). File a
  follow-up Issue to add the missing translation.
- External links (GitHub Issues, upstream specs, RFCs) may be in either
  language and do not need a marker.

---

## 3. Self-contained OSS quality

All READMEs, documentation files, and Issue bodies must be understandable
to a first-time contributor who has no prior context on the repository or
its history.

**Prohibited in any repo-committed document or Issue body**:

- Session or conversation identifiers (`session-NN`, "last session",
  "previous session", etc.).
- Insider pronouns ("you and I", "as we discussed", "私", "あなた").
- References to local, gitignored files (e.g. `.resume-prompt.md`, personal
  notes, scratchpad files).
- Un-explained project-internal jargon without a link to a definition.
- Time-relative language without an absolute date ("yesterday", "recently"
  → use `YYYY-MM-DD`).

**Required in every README**:

- Purpose sentence — what does this module do, in one sentence.
- Scope boundaries — what it does not do; what other modules do instead.
- Public API surface — what does it export; what should callers import.
- Dependencies — which other modules or external systems does it use.
- Constants and configuration — see [§5](#5-constants-and-configuration).
- Testing pointer — how to run the module's tests.
- Ownership / area lead — may be `maintainers@` if no single owner.

Every new module README starts from the boilerplate at
[`.github/TEMPLATE_MODULE_README.md`](../../.github/TEMPLATE_MODULE_README.md).

---

## 4. Source-code comment language

**Default: English.** Every comment (line comment, docstring, TODO/FIXME
marker, block comment) is written in English unless it falls into an
explicitly permitted Japanese-comment category listed below. The content
rules for comments, docstrings and YAML headers are in
[§4.1](#41-comment-rules-for-yaml-data-files-and-python-code).

**Permitted Japanese-comment categories**:

1. **JP-Core / JP-CLINS profile invariants.** When a comment exists to
   document a Japanese healthcare profile constraint (e.g. "JP eCS
   requires `MedicationRequest.status='completed'`") and the surrounding
   variable / element names come from the Japanese spec vocabulary
   (`検体検査`, `処方せん`, `救急`, etc.), Japanese is permitted so that
   Japanese-locale contributors can cross-reference the spec text.
2. **JLAC10 / JJ1017 / MEDIS code-system specifics.** Comments that quote
   or explain a Japanese code-system entry (five-axis JLAC10, JJ1017
   procedure code, MEDIS drug master, YJ code, HOT code) may include the
   original Japanese text of the code entry.
3. **Verbatim quotes from Japanese authoritative sources** (厚生労働省
   通知, JAHIS technical reports, jpfhir.jp implementation guides). Quote
   the source in Japanese and add a one-line English gloss so an
   English-only reader can navigate.

**All other comments must be English**, including:

- Simulator core (`clinosim/simulator/`)
- Audit / eval / benchmark harnesses
- Non-JP module business logic
- Test files
- CLI help strings (use gettext-style locale files for translation)

A comment that only says "Japanese output" or "JP handling" without
quoting the spec text does **not** qualify for the Japanese exception —
write it in English.

### 4.1 Comment rules for YAML data files and Python code

One comment policy covers the YAML data files and the Python source. The aim is that a reader who knows neither clinosim nor medical informatics can tell what a file or function is, what it changes in the generated data, and what each medical term and number means. This section adds to §4 (comment language) and does not replace it: the language rule of §4 applies to both, with the YAML extension below. Where a rule here and a rule above differ, this section governs the points it names (header, docstring and key-comment content) and §4 governs the language.

**YAML header (every YAML under `clinosim/` and `datasets/*/spec.yaml`).** Comment lines before the first key (after `---` if present) carry seven labels, each with text:

| Label | Content |
|---|---|
| `What it is:` | 1 to 3 plain sentences, no jargon. |
| `Affects:` | Which generated output changes when the file changes. |
| `Read by:` | The module or loader that reads it (for maintainers). |
| `How to edit:` | Safe-edit rules; the file is edited as text only. |
| `Units:` | The unit of every numeric value, or `n/a` when the file has no numeric value. |
| `Source:` | The `metadata.sources` entry, a named authority, or "modelling choice of this simulator". |
| `Terms:` | Each term or abbreviation used, with a plain meaning, or a pointer to [`docs/reference/glossary.md`](../reference/glossary.md) plus the few terms specific to this file (`n/a` allowed for a tiny file). |

Maintainer history (issue numbers, decision ids, source notes) is kept, below the seven labels, under `History:` or `Notes:`; its content is never deleted, but it is rewritten to be self-contained (next paragraph).

**Every comment is self-contained.** This applies to every comment and docstring in YAML and Python, including `History:` and `Notes:`, and follows §3. A comment states its meaning in its own words: a reader who has only this file must understand it without opening an issue, a pull request, another document or the git history. An issue or PR number, a decision id or a link may follow the explanation as a pointer for more detail, never replace it (write "rounded to whole days because the source table reports days (Issue #123)", not "see #123"). Session or conversation labels, insider references ("as discussed", "the previous fix"), local or gitignored paths and time-relative words without a date are not allowed in comments; replace them with the fact they stood for.

**YAML key comments.** A comment is required on the first use of a medical or statistical term or abbreviation, on a numeric parameter whose unit is not obvious from the key, on every enumerated string value (what each value means) and on every list whose order matters. A repeated structure (the 48 encounter files, the disease files) is documented once, in the header `Terms:` or the directory `README.md` / `README.ja.md` "How to read these files" section, not per entry.

**Python.** Under `clinosim/`: every module has a docstring whose first paragraph says in plain words what the module does and which generated output it affects. A public function or class that encodes clinical or statistical logic has a docstring that explains the rule in plain words, the units of its parameters and return value, and the source of any clinical number (or "modelling choice"). A medical term or abbreviation is explained at its first use in a module, or the module links to [`docs/reference/glossary.md`](../reference/glossary.md). Inline comments explain why, not what. A numeric constant that remains in code (the rest move to YAML, §5) carries its unit and source. Private helpers (a leading `_`), properties and functions of at most two statements need no docstring. Test modules keep a one-line purpose docstring; they are exempt from the clinical-docstring rule.

**What must not be in these comments.** The first paragraph of a module docstring, and the YAML `What it is:`, `Affects:` and `Units:` lines, carry no internal label: no issue number, decision id (`AD-nn`), session label, pull-request number, and for YAML no RNG, golden-file or internal-path jargon. History goes below, under `History:` / `Notes:` or a later paragraph, or stays in git.

**Language.** English by default, as in §4. For YAML, Japanese may be added for Japan-specific content (`locale/jp`, Japanese code systems and code mappings) and for verbatim quotes of Japanese authorities with an English gloss; `What it is:` and `Affects:` are always English. For Python only the three categories of §4 apply.

**Where long explanations go.** The directory README for a file family, [`docs/reference/glossary.md`](../reference/glossary.md) for shared terms (and its Japanese counterpart), and the specification documents for rules; a comment points to them instead of repeating them.

**How to check.** `python scripts/check_comments.py` checks both halves in one command (`--ratchet` for development, `--measure` for counts by package); `python scripts/check_yaml_comment_only.py` proves that a documentation-only YAML edit left the data unchanged. The guard is `tests/unit/repo/test_comment_standard.py`, with two allow-lists (`yaml_header_allowlist.txt`, `python_docstring_allowlist.txt`) that may only shrink: a file or item that conforms leaves the list, and a new file must conform. Both lists are empty at a release ([release checklist](../development/release-checklist.md)). The review item is in [Editing and checking clinical content](../clinical/editing-and-checking.md).

Related: the YAML rules are listed with their guard in [`configuration-and-reference-data-spec.md`](configuration-and-reference-data-spec.md) §2.

---

## 5. Constants and configuration

Every scalar constant, threshold, cutoff, or magic number that affects
patient state, clinical logic, resource output, or a user-visible number
must be:

1. **Named** — never inlined as a bare literal in the middle of an
   expression.
2. **Docstring-annotated** with:
   - purpose — what does it mean,
   - unit — mg/dL, days, count, probability, …,
   - source / rationale — clinical reference, spec section, empirical
     tuning, link to a design ADR or external source.
3. **Located** by the rule in §5.1.

Bare `MAGIC_NUMBER = 42` without a docstring is a review-blocker.

### 5.1 YAML or Python

Decide by what the value is keyed by and who changes it.

**YAML** — data. A module's `reference_data/`, `clinosim/locale/<country>/`
or `clinosim/config/`, written and loaded as the
[code-mapping specification](code-mapping-and-localization-spec.md) §3
prescribes (`metadata.kind`, `clinosim.datafiles.load_data_yaml`), and
validated at load against every identifier it references:

- tables keyed by domain identifiers — disease ids, codes, drug keys, age
  bands, sex, country: rule tables, dispatch tables, per-condition
  parameters;
- epidemiology and calibration values a domain expert tunes against
  published statistics — prevalence, incidence, rates, distributions;
- any value that differs by country.
- measured-value cut-offs, doses, age tiers and criteria that a guideline,
  label or statistic states, with the source in the file's `metadata`.

**Python** — constants of an algorithm, in a private module next to the
code that reads them:

- the coefficients, exponents, floors and cut-points of one formula, whose
  meaning is the formula itself (changing one without the formula makes no
  sense);
- RNG salts and seed offsets;
- the fallback default of a YAML key (the YAML value wins), kept in
  `_<topic>_defaults.py` or in the model default, never in both and never
  restated by `.get(key, default)`;
- enums, dictionary keys and format strings.

Python keeps these type-checked, navigable by name and documented where
they are used, with no load step that can drift from the code. Name the
module `_<topic>_thresholds.py` (cut-points and coefficients) or
`_<topic>_defaults.py` (YAML fallbacks); a constant that is part of a
module's API lives in its `__init__.py`, and a typed configuration model in
`clinosim/types/config.py`.

A Python table keyed by domain identifiers is data and moves to YAML. A
table of formula coefficients stays in Python even when it is long.

A branch on country, age or sex that **selects a value**
(`if is_jp(country): x = ...`, `if age < 18: ...`) is a table keyed by
those identifiers written as code, and the same rule applies: the values
move to YAML and the code looks them up. Only a structural difference that a
profile or spec mandates stays a code branch (the grand design in
[implementation-rules](implementation-rules.md#grand-design-code-and-data-are-separated)).

---

## 6. Dead-code hygiene

- CI runs `ruff check` (which includes F401 unused import and F841 unused
  local) as errors in the merge-blocking `Static checks (ruff, format, mypy, vulture, build)`
  job. This is baseline.
- CI also runs `vulture` at 60 % confidence against a project-level
  by-design whitelist ([`.vulture-whitelist.py`](../../.vulture-whitelist.py))
  on every PR (a step of the merge-blocking `Static checks` job). Any new finding
  not covered by an existing whitelist entry fails the job.
- The whitelist is categorised. When adding a new entry, place it under
  the correct category (dataclass / Pydantic fields; Protocol / ABC
  signatures; test-only public API; test-referenced constants;
  attributes set by one module and read by another; delete candidates
  pending removal). See the file header for full category definitions.
- The 60 % threshold was chosen after reconnaissance: at 80 % the tree
  yields only a single finding (ruff F401 already sweeps the
  unused-imports class that dominates the 80–99 % band), so 60 % is the
  useful signal band for this codebase.
- When removing dead code, prefer full deletion. Do not leave "removed by
  X" placeholder comments — the commit history is the authoritative
  record.

---

## 7. Contributing workflow

- Never commit directly to `master`. Every change lands via a branch + PR
  + CI + merge.
- Every commit is signed off (`Signed-off-by:` trailer). The DCO CI job
  blocks merges when any commit is missing the trailer.
- Every commit is `ruff format`-clean and `ruff check`-clean.
- One logical change per PR. Do not bundle unrelated refactors.
- CHANGELOG entry required for user-facing behaviour changes.
- Test plan required in every PR description.

See [`CONTRIBUTING.md`](../../CONTRIBUTING.md) for the full contribution
workflow, including local setup, DCO signoff mechanics, and CI job
descriptions.

---

## 8. How to change this policy

This policy governs a large portion of the codebase and every future PR.
Changes to it are not routine. To propose a change:

1. Open a GitHub Issue describing the change, its motivation, and its
   expected impact on existing code and documentation.
2. Get maintainer agreement on the direction before opening a PR.
3. The PR updates this document, updates any downstream pointers
   (`AGENTS.md`, `CONTRIBUTING.md`, both top-level READMEs), and includes a
   `## Change history` entry below with the date and a one-sentence
   summary.
4. If the change tightens the policy, file follow-up Issues for any
   existing code / documentation that will fall out of compliance, so the
   codebase catches up rather than being left with a mixed standard.

### Change history

- **2026-08-09** — Policy created. Extracted from §2 of the campaign
  design spec at
  [`docs/superpowers/specs/2026-08-09-doc-code-quality-campaign-design.md`](../superpowers/specs/2026-08-09-doc-code-quality-campaign-design.md).
- **2026-11-04** — §5.1 added: which constants live in YAML and which in
  Python modules.
- **2026-11-10** — §5.1 extended with the code and data separation rule (a
  branch on country, age or sex that selects a value moves to YAML); §6 names
  the merge-blocking CI job that runs `ruff check`.
- **2026-11-25** — §6 names the merge-blocking `Static checks` job that now
  runs ruff, format, mypy, vulture and the build.
- **2026-12-03** — §5.1 states the YAML and code placement rule: measured
  values with a source go to YAML, and the fallback default of a YAML key is
  kept in one place only.
