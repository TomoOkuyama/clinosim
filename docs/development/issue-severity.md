# Issue severity

Every bug or data-quality issue carries one severity: **Critical**, **High**, **Medium** or **Low**. The severity says how wrong the generated record is for someone who uses it. It decides the order of work, not whether an issue is worth filing. This page defines the levels, how to assign one and what each level means for the work.

## Why a severity

clinosim generates clinical records that are compared against clinical practice. Reading the code or a generated record closely almost always finds another difference from practice, so new issues are found faster than they are fixed. Without an explicit severity, every difference looks equally urgent and work never converges. The severity separates records that are wrong in a way a clinician or a downstream user would reject from records that are only less realistic than they could be.

## Levels

| Level | Definition | Typical evidence |
|---|---|---|
| **Critical** | The record shows care that would harm a patient, or a sequence of events that cannot happen. A clinician reading it would reject the record, and a model trained or tested on it would learn something dangerous. | A drug given that the record's own data contraindicates (a bleed, a renal function, an allergy, the patient's age); an anticoagulant continued or restarted against the record's own hold; an adult dose given to a child; an event dated after the patient's death or before the stay began; a standard, time-critical treatment entirely absent where the record states its indication. |
| **High** | The record is clinically incoherent in a way a clinician notices at once, but it does not show harmful care. Or the defect is a structural gap that affects most records of a common path. | Treatment without the diagnosis it treats; a diagnosis or protocol with its key treatment missing (no harmful drug given); a laboratory value that contradicts the record's own treatment for days; a gap in a drug that must not be interrupted; an administration with no dose; a defect present in nearly every stay. |
| **Medium** | The record is plausible but less realistic than practice, or inconsistent in a detail a careful reviewer finds. Nothing in it is unsafe or impossible. | Dose timing or duration that differs from the label; a missing step-down or switch that practice usually makes; a FHIR element with a valid but imprecise meaning; an identifier that is stable for the data but not by design; an English word left in a Japanese text that is still understood. |
| **Low** | Internal quality: the output is correct, or the defect is not visible in any output. | Refactoring, naming, a stale document or comment, test infrastructure, a latent defect in data no code path reads, a grammar slip in a rarely shown phrase. |

## How to assign a severity

Answer the questions in order and stop at the first yes.

1. Would following this record harm a patient, or does it state something that cannot happen (time order, life and death, age)? → **Critical**.
2. Would a clinician reading this record see at once that it does not add up, or is the defect in most records of a common path? → **High**.
3. Does the record differ from practice or from a source (label, guideline, specification) in a way a careful reviewer finds? → **Medium**.
4. Otherwise → **Low**.

Further rules:

- **Judge the record, not the code.** A one-line bug that gives a child an adult dose is Critical; a large refactoring is Low.
- **Judge the effect the issue states, measured on output.** An issue states how it was observed (a forced scenario or a cohort) and, if known, how often it occurs in a normal cohort. A defect seen only in a forced scenario keeps its level, because forced scenarios represent real patients the cohort produces less often; frequency moves an issue up at most one level (Medium → High when it affects most stays), never down from Critical.
- **A missing feature is not a defect** unless the record states the indication and shows its absence. A protocol that names a reversal agent and never orders it is High or Critical; a population without dialysis patients is a Medium feature gap.
- **Sources.** A level that rests on a clinical claim (a contraindication, a time limit) cites the source the issue author read, in the issue. When the source is not yet read, the issue carries `needs-source` and the level is provisional.
- **One level per issue.** An issue that mixes levels is split.

## Recording the severity

- The issue body states the level in its first section: `Severity: High — <one sentence why>`.
- The issue carries the label `severity:critical`, `severity:high`, `severity:medium` or `severity:low`.
- When work shows that the level was wrong, change the label and add a comment saying why.

## What each level means for the work

| Level | When it is worked | Filing |
|---|---|---|
| Critical | Before any other work; in parallel with other Critical issues when they touch different code. | Always its own issue. |
| High | After the open Critical issues; ahead of planned feature work. | Always its own issue. |
| Medium | In planned batches by area (for example, all chemotherapy timing issues together). | Its own issue. |
| Low | When the area is touched anyway, or in a periodic clean-up. | A line in the area's collector issue is enough; a separate issue only when a pull request is planned. |

A finding made while working on another issue is assigned a level before it is filed. A Critical or High finding is filed at once. A Medium or Low finding is filed or recorded without starting work on it, so the current work is not widened.
