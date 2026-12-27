"""Shared pytest fixtures (Issue #567).

Currently exports:

- ``patient_factory`` — canonical ``PatientProfile`` builder used by unit
  and integration tests. Replaces the 5 near-duplicate local ``_patient()``
  helpers that had drifted across test files. See `tests/README.md § Fixture
  policy` for the convention.
- ``patient_dict_factory`` — canonical shallow-dict builder for tests that
  go through the FHIR builder path (which reads a CIF-shape dict directly,
  bypassing ``PatientProfile``). Currently exercised by
  ``test_fhir_patient_codes_yaml.py``.
- ``stay_factory`` / ``record_factory`` — ``tests/factories`` builders (Issue
  #4591): a forced stay that reaches its path by construction, and a minimal
  ``CIFPatientRecord``.

Not covered here (deliberately, per the current AGENTS.md scope):

- Nested CIF-shaped fixtures used by ``test_narrative_context_wiring.py``.
  That file builds a full patient + encounters + orders + docs bundle whose
  shape is too test-specific to promote to a shared fixture.
- ``SimpleNamespace``-shaped stand-ins (``test_archetype_modifiers.py``,
  ``test_select_archetype_modifiers.py``, ``test_hai_lab_lift.py``). Those
  exist to test code paths that only need attribute access, not a full
  ``PatientProfile``. Promoting them to a shared factory would obscure the
  intent (attribute-only stand-in) rather than clarify it.
"""

from __future__ import annotations

import os
from datetime import date

import pytest

from clinosim.codes import fetched as _fetched
from clinosim.codes.sources import source as _manifest_source
from clinosim.modules.newborn import reset_perinatal_baseline_tracker
from clinosim.types.patient import ChronicCondition, HomeMedication, PatientProfile


def _snomed_installed() -> bool:
    """True when the developer installed SNOMED CT content (``clinosim terminology fetch snomed-ct``)."""
    return _fetched.is_installed(_manifest_source(_fetched.SNOMED_SOURCE))


@pytest.fixture(autouse=True)
def _isolate_enricher_registry():
    """Issue #3045 — the enricher registry (``simulator.enrichers._ENRICHERS``
    and its ``_BUILTINS_REGISTERED`` flag) is module-level state. A test that
    calls ``register_builtin_enrichers()`` (directly or through ``run_beta``)
    left every built-in enricher registered for the tests that ran after it
    in the same worker, so a test that runs an enricher stage (e.g.
    ``simulate_delivery_encounter``) passed or failed depending on the test
    order and the xdist split. Each test now starts from, and leaves, the
    registry as it found it."""
    from clinosim.simulator import enrichers

    saved = dict(enrichers._ENRICHERS)
    saved_flag = enrichers._BUILTINS_REGISTERED
    yield
    enrichers._ENRICHERS.clear()
    enrichers._ENRICHERS.update(saved)
    enrichers._BUILTINS_REGISTERED = saved_flag


@pytest.fixture(autouse=True, scope="module")
def _isolate_enricher_registry_per_module():
    """The same isolation at module scope. A module-scoped fixture that runs a
    simulation (``run_forced`` registers the built-in enrichers) runs outside
    the per-test fixture above, so the registry it filled stayed filled for the
    modules after it on the same worker: a test that compares two runs of the
    pipeline (``test_open_unknown_condition_stay_cut_4345``) then got one more
    order (the venous thromboembolism prophylaxis) when it ran after such a
    module. Each module starts from, and leaves, the registry as it found it."""
    from clinosim.simulator import enrichers

    saved = dict(enrichers._ENRICHERS)
    saved_flag = enrichers._BUILTINS_REGISTERED
    yield
    enrichers._ENRICHERS.clear()
    enrichers._ENRICHERS.update(saved)
    enrichers._BUILTINS_REGISTERED = saved_flag


@pytest.fixture(autouse=True)
def _reset_perinatal_baseline_tracker() -> None:
    """Issue #1736 — the once-per-newborn hearing + metabolic screen
    dedup tracker is module-level state in
    ``clinosim.modules.newborn.engine``. Tests that re-run
    ``enrich_newborn`` on a shared ``POP-xxx-BABY`` id across sibling
    tests would otherwise see leaked state (the hearing / metabolic
    Procedure silently suppressed on the second test because an earlier
    test already fired for the same patient_id). Clear it before every
    test so each test starts from a clean slate — same pattern as
    production, where ``run_beta`` resets the tracker at the top of
    every ``simulate()``.
    """
    reset_perinatal_baseline_tracker()


@pytest.fixture(autouse=True)
def _reset_practitioner_emit_tracker() -> None:
    """Issue #4245 — the FHIR export builds each Practitioner once per
    process (``inline_bb._PRACTITIONER_EMITTED``) and clears that tracker at
    the start of every export. A test that calls a bundle builder directly
    does not, so a staff id emitted by an earlier test of the same worker was
    not emitted again and the later test failed depending on the xdist split.
    Clear it before every test, as production does before every export."""
    from clinosim.modules.output.fhir_r4.lib.inline_bb import reset_practitioner_cache

    reset_practitioner_cache()


@pytest.fixture
def select_all(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every eligible adult enters the health-checkup subset, by construction (rate 1.0)."""
    from clinosim.modules.health_checkup import engine

    monkeypatch.setattr(engine, "HEALTH_CHECKUP_SUBSET_RATE", 1.0)


@pytest.fixture
def patient_factory():
    """Return a callable that builds a ``PatientProfile`` from a kwargs subset.

    Consolidates the ``_patient()`` helpers previously duplicated across ≥5
    test files with divergent signatures.

    Args accepted by the returned callable:

    - ``patient_id`` (default ``"POP-000001"``)
    - ``age`` (default ``65``)
    - ``sex`` (default ``"M"``)
    - ``household_id`` (default ``None`` — dataclass default applies)
    - ``date_of_birth`` (default: derived from ``age`` as ``date(2026 - age,
      1, 1)`` — matches ``test_immunization.py``'s legacy behaviour)
    - ``current_meds`` (list[str], drug names — promoted to
      ``HomeMedication`` because attribute-assign on ``PatientProfile``
      bypasses ``__post_init__`` normalisation; see Issue #452 PR 3)
    - ``chronic_icds`` (list[str], ICD codes — promoted to
      ``ChronicCondition``)
    - ``chronic_conditions`` (list[ChronicCondition], escape hatch for tests
      that need severity_score or other non-default fields)
    - ``baseline_chronic_medications`` (list[HomeMedication], for tests that
      simulate an activator populate)

    Returns the built ``PatientProfile`` — never a factory of factories.
    """

    def _make(
        patient_id: str = "POP-000001",
        age: int = 65,
        sex: str = "M",
        household_id: str | None = None,
        date_of_birth: date | None = None,
        current_meds: list[str] | None = None,
        chronic_icds: list[str] | None = None,
        chronic_conditions: list[ChronicCondition] | None = None,
        baseline_chronic_medications: list[HomeMedication] | None = None,
    ) -> PatientProfile:
        dob = date_of_birth if date_of_birth is not None else date(2026 - age, 1, 1)
        kwargs: dict = {"patient_id": patient_id, "age": age, "sex": sex, "date_of_birth": dob}
        if household_id is not None:
            kwargs["household_id"] = household_id
        if chronic_conditions is not None:
            kwargs["chronic_conditions"] = chronic_conditions
        elif chronic_icds is not None:
            kwargs["chronic_conditions"] = [ChronicCondition(code=c) for c in chronic_icds]
        p = PatientProfile(**kwargs)
        # attribute-assign bypasses PatientProfile.__post_init__, so drug-name
        # strings must be promoted to HomeMedication explicitly (Issue #452 PR 3).
        if current_meds is not None:
            p.current_medications = [HomeMedication(drug_name=m) for m in current_meds]
        if baseline_chronic_medications is not None:
            p.baseline_chronic_medications = list(baseline_chronic_medications)
        return p

    return _make


@pytest.fixture
def patient_dict_factory():
    """Return a callable that builds a shallow CIF-shape patient dict.

    Used by FHIR-emit tests that call `_build_patient(patient_dict, country)`
    directly (bypassing PatientProfile). The dict shape matches what the CIF
    reader produces for the patient record — top-level keys only.

    Args accepted:

    - ``patient_id`` (default ``"P1"``)
    - ``sex`` (default ``"F"``)
    - ``name`` dict (default ``{"family_name": "Smith", "given_name": "Jane"}``)
    - ``marital`` — added as ``marital_status`` when truthy
    - ``lang`` — added as ``preferred_language`` when truthy
    - ``**extra`` — merged into the returned dict (escape hatch for tests
      that need a field not on the shared list)
    """

    def _make(
        patient_id: str = "P1",
        sex: str = "F",
        name: dict | None = None,
        marital: str = "",
        lang: str = "",
        **extra: object,
    ) -> dict:
        p: dict = {
            "patient_id": patient_id,
            "name": name if name is not None else {"family_name": "Smith", "given_name": "Jane"},
            "sex": sex,
        }
        if marital:
            p["marital_status"] = marital
        if lang:
            p["preferred_language"] = lang
        p.update(extra)
        return p

    return _make


@pytest.fixture
def cif_record_dict_factory():
    """Return a callable that builds a CIF-shape structural record dict.

    That is what the CIF reader reads from ``cif/structural/patients/<key>.json``, for the export tests that write
    one to disk themselves. Args accepted:

    - ``patient_id`` (default ``"P1"``), ``encounter_id`` (default ``"ENC-1"``)
    - ``start`` — the encounter's ``admission_datetime`` (default ``"2025-01-05T09:00:00"``)
    - ``encounter_type`` (default ``"outpatient"``)
    - ``patient`` — merged into the patient dict
    - ``**extra`` — merged into the record (``family_history``, ``lab_results`` and the like)
    """

    def _make(
        patient_id: str = "P1",
        encounter_id: str = "ENC-1",
        start: str = "2025-01-05T09:00:00",
        encounter_type: str = "outpatient",
        patient: dict | None = None,
        **extra: object,
    ) -> dict:
        record: dict = {
            "patient": {
                "patient_id": patient_id,
                "date_of_birth": "1960-01-01",
                "sex": "female",
                **(patient or {}),
            },
            "encounters": [
                {
                    "encounter_id": encounter_id,
                    "encounter_type": encounter_type,
                    "admission_datetime": start,
                }
            ],
        }
        record.update(extra)
        return record

    return _make


@pytest.fixture
def stay_factory():
    """Return ``tests.factories.build_stay``: a forced stay that reaches its path by
    construction (a forced complication, hospital-acquired infection, death day or
    alive-through day) and fails naming the fired-counter path in ``expect`` that did
    not fire (Issue #4591). A test reaches a path by forcing it, never by choosing a seed."""
    from tests.factories import build_stay

    return build_stay


@pytest.fixture
def record_factory():
    """Return ``tests.factories.build_record``: a minimal ``CIFPatientRecord`` for the
    enricher and document tests that build one by hand (Issue #4591)."""
    from tests.factories import build_record

    return build_record


def pytest_runtest_setup(item: pytest.Item) -> None:
    """Skip a test marked ``needs_fetched("<source id>")`` with a clear reason when that fetch-required
    source is not in the terminology cache (fetched-terminology spec, section 7). A test marked ``needs_snomed``
    asserts display text only the user's own SNOMED CT content has (a concept the bundled Global Patient Set does not
    list) and is skipped unless the developer installed it."""
    from clinosim.codes import fetched
    from clinosim.codes.sources import source as manifest_source

    if item.get_closest_marker("needs_snomed") and not _snomed_installed():
        pytest.skip(
            "asserts SNOMED CT display text: install your own SNOMED CT content "
            "(`clinosim terminology fetch snomed-ct --snomed-rf2 PATH --accept-license snomed-ct`)"
        )

    for marker in item.iter_markers("needs_fetched"):
        for source_id in marker.args:
            if not fetched.is_installed(manifest_source(source_id)):
                pytest.skip(
                    f"needs the fetched source {source_id!r}: run `clinosim terminology fetch --country <cc>` first"
                )


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]):  # type: ignore[no-untyped-def]
    """A test that generates Japanese data and meets a fetch-required source that is not installed is skipped
    on a developer machine, with the fetch command; in CI (``$CI`` set) it fails, because every CI job fetches
    the sources of the countries it generates (fetched-terminology spec, sections 6 and 7)."""

    from clinosim.codes.fetched import FetchedContentMissingError

    outcome = yield
    report = outcome.get_result()
    if (
        call.excinfo is not None
        and call.excinfo.errisinstance(FetchedContentMissingError)
        and not os.environ.get("CI")
        and report.failed
    ):
        report.outcome = "skipped"
        report.longrepr = (str(item.path), item.location[1] or 0, f"needs fetched content: {call.excinfo.value}"[:300])
