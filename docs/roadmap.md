# Roadmap

The authoritative roadmap for **clinosim** is the issue tracker on GitHub. This page says how to read it. There are no GitHub milestones; planned work is tracked as issues and umbrella ("META") issues.

## Where to look

- **Open work**: [all open issues](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen) and the [umbrella issues](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen+label%3Ameta), each of which bundles child issues.
- **By severity** (definitions in [`docs/development/issue-severity.md`](development/issue-severity.md)): [`severity:critical`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen+label%3Aseverity%3Acritical), [`severity:high`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen+label%3Aseverity%3Ahigh), [`severity:medium`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen+label%3Aseverity%3Amedium), [`severity:low`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen+label%3Aseverity%3Alow).
- **By area**: the [`domain:*`](https://github.com/TomoOkuyama/clinosim/labels?q=domain) labels name the module an issue belongs to (for example `domain:disease`, `domain:locale-jp`, `domain:locale-us`), and [`data-quality`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen+label%3Adata-quality), [`clinical-coherence`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen+label%3Aclinical-coherence) and [`statistical-coherence`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen+label%3Astatistical-coherence) name the kind of finding.
- **Where help is wanted**: [`good first issue`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen+label%3A%22good+first+issue%22), [`help wanted`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen+label%3A%22help+wanted%22) and [`needs-source`](https://github.com/TomoOkuyama/clinosim/issues?q=is%3Aopen+label%3Aneeds-source) (a clinical number, code or dose that still needs a source read). These labels are used as issues need them; a list can be empty at any time.
- **Recently completed**: the [CHANGELOG](https://github.com/TomoOkuyama/clinosim/blob/master/CHANGELOG.md).

## Outlook

- The next release is the v0.8.0 line; its scope is the issues and the [`[Unreleased]`](https://github.com/TomoOkuyama/clinosim/blob/master/CHANGELOG.md) section of the CHANGELOG. Release timing is decided by the maintainer and is not promised here.
- After v0.8.0, [#4753](https://github.com/TomoOkuyama/clinosim/issues/4753) is planned: moving the clinical values that still live in Python into validated YAML with sources, so that clinicians can edit them as data. Until then the list in [editing and checking](clinical/editing-and-checking.md#what-lives-in-code-and-how-to-request-a-change) shows what needs an issue instead of an edit.
- Clinical corrections from outside contributors are welcome at any time: see [for clinicians](clinical/README.md).

Design notes and architectural decisions live under [`docs/design-notes/`](https://github.com/TomoOkuyama/clinosim/tree/master/docs/design-notes) and (as they harden) [`docs/architecture/`](https://github.com/TomoOkuyama/clinosim/tree/master/docs/architecture).

## Contributing to the roadmap

- Propose a new item by opening a GitHub issue (the [issue templates](https://github.com/TomoOkuyama/clinosim/issues/new/choose) set the label; a maintainer adds the severity and `domain:*` labels).
- Reference the issue number in any design note or PR that implements it. This keeps the roadmap connected to the code without duplicating status in a static file.
- See [CONTRIBUTING.md](https://github.com/TomoOkuyama/clinosim/blob/master/CONTRIBUTING.md) for the PR flow.
