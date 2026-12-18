# clinosim Design Guidelines

The design of clinosim is documented under [`docs/architecture/`](docs/architecture/README.md). This page points to the right file.

- **[Design principles](docs/architecture/design-principles.md)** — realism above all, modular architecture, LLM integration, simulation modes, folder structure, inter-module interface conventions, naming conventions.
- **[Architecture notes](docs/architecture/architecture-notes.md)** — per-module architectural notes (code system, FHIR bulk data, snapshot semantics, hospital configuration layout, vital sign patterns, identifiers, EHR enrichment, extensibility), the clinical document module (FHIR DocumentReference), the LLM service architecture (pluggable providers and YAML prompts), and the table of all architecture decisions (AD-1 to AD-74).
- **[ADR history](docs/architecture/adr-history.md)** — the architecture decision records with their rationale (`### AD-NN` sections), and how to record a new one.

## Related documentation

- **[docs/architecture/README.md](docs/architecture/README.md)** — architecture navigation (module layering, data flow, dependency graph).
- **[docs/design-guides/](docs/design-guides/)** — the binding specifications that code and data follow.
- **[MODULES.md](MODULES.md)** — module-level index.
