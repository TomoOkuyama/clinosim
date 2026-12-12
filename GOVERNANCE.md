# Governance

[日本語](GOVERNANCE.ja.md)

clinosim is an independent open-source project with one maintainer, [@TomoOkuyama](https://github.com/TomoOkuyama). This page says who decides what, how clinical content is reviewed, and what happens when the maintainer is not available.

## Decisions

- The maintainer makes the final decision on every change: code, clinical content, terminology, releases and this policy.
- Design questions are discussed in the issue or pull request before the code is written; a change that touches several modules, or changes the generated data of every cohort, is agreed in an issue first.
- The rules a decision follows are written down: [`CONTRIBUTING.md`](CONTRIBUTING.md), [`DESIGN.md`](DESIGN.md), the design guides under [`docs/design-guides/`](docs/design-guides/) and the versioning policy in [`CHANGELOG.md`](CHANGELOG.md). When a decision changes a rule, the same pull request changes the document.

## Clinical content review

- A change to a clinical value (a dose, a rate, a reference range, a disease course, Japanese or English clinical wording) needs a source: the guideline, the package insert or label, or the statistics publication the value comes from, cited where the value lives (see [`docs/clinical/`](docs/clinical/README.md)).
- Today the maintainer reviews every clinical change by reading the cited source and checking that the value matches it. A source that cannot be opened, or that does not state the value, blocks the change until it is resolved.
- **Clinical reviewers are wanted.** Physicians, nurses, pharmacists, laboratory and terminology specialists and epidemiologists, in the US or in Japan, who are willing to review changes in their area can say so in an issue or a Discussion. A reviewer who has reviewed changes in an area is added for that area in [`.github/CODEOWNERS`](.github/CODEOWNERS); code-owner review is then turned on for that path.
- Where guidelines disagree (between countries or between societies), each country uses its own source, and the pull request records the other source and why it was not used.

## When the maintainer is unavailable

- Issues and pull requests may wait; there is no service-level promise. Security reports follow [`SECURITY.md`](SECURITY.md).
- Released versions stay available on PyPI and GitHub; the data of a release is reproducible from its version and options without the maintainer.
- The project is MIT-licensed: anyone may fork it. If the maintainer can no longer maintain it, the intention is to hand the repository to an active contributor or to state in the README that it is unmaintained.

## Changes to this policy

Proposed in an issue or pull request; decided by the maintainer.
