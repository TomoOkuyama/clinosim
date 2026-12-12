"""Configuration types of the simulator (the simulator configuration, the healthcare system and LLM service settings,
the forced scenario and the patient profile used by test commands), loaded from YAML and validated with Pydantic."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from clinosim.country_profile import SupportedCountry

#: exclude `PatientProfile` from `import *` so it does not collide
# with the dataclass of the same name in `types/patient.py` (used at runtime
# by simulator/inpatient/outpatient/emergency). Direct `from clinosim.types.
# config import PatientProfile` sites (cli.py + tests) keep working — only
# the star-import in `types/__init__.py` is intercepted.
__all__ = [
    "ForcedComplication",
    "ForcedScenario",
    "HealthcareSystemConfig",
    "LLMProviderConfig",
    "LLMServiceConfig",
    "SimulatorConfig",
    "load_patient_profile",
]


class HealthcareSystemConfig(BaseModel):
    """Country-specific configuration. Loaded from clinosim/config/{us,japan}.yaml
    by ``modules.healthcare_system.loader.load_healthcare_config``."""

    country: str  # "JP" | "US"

    # Clinical practice: scales the daily lab-order frequency. The former
    # discharge_criteria / target_los_multiplier / *_code_system fields were
    # read by no code and are removed (#2208); code systems are chosen per
    # country in clinosim/codes and LOS comes from the disease protocols.
    lab_frequency_multiplier: float = 1.0


class LLMProviderConfig(BaseModel):
    """Configuration for a single LLM provider."""

    provider: str = "none"  # "bedrock_gateway" | "anthropic_direct" | "openai_compatible" | "local" | "none"
    mode: str = "none"  # "llm" | "template" | "none"

    # Model tier mapping (clinosim tier → actual model ID)
    model_map: dict[str, str] = {
        "small": "",
        "medium": "",
        "large": "",
    }

    # Provider-specific settings (keyed by provider name)
    bedrock_gateway: dict = {}  # url, api_key_env, timeout_seconds, ...
    anthropic_direct: dict = {}  # api_key_env, ...
    openai_compatible: dict = {}  # base_url, api_key_env, model, ...
    local: dict = {}  # endpoint, model, ...

    # Resilience
    timeout_seconds: int = 30
    retry_attempts: int = 3
    retry_backoff_seconds: float = 2.0

    # Budget
    max_tokens_per_run: int | None = None
    fallback_on_budget_exceeded: str = "template"


class LLMServiceConfig(BaseModel):
    """LLM configuration with separate JUDGMENT and NARRATIVE providers."""

    judgment: LLMProviderConfig = LLMProviderConfig()
    narrative: LLMProviderConfig = LLMProviderConfig()

    # Shared cache settings
    cache_enabled: bool = True
    cache_max_entries: int = 5000
    cache_persist_to_disk: bool = True


class ForcedComplication(BaseModel):
    """A complication of the disease protocol made to fire on one hospital day
    of a forced stay (Issue #3976). Test-only: read by ``run_forced`` alone
    (``simulator/forced_complications.py``), never by a population run."""

    model_config = {"extra": "forbid"}

    name: str  # a complication ``name`` of the forced disease's protocol
    # Hospital day of the onset; the daily loop evaluates complications from day 1 (day 0 is the admission day).
    day: int = Field(ge=1)


class ForcedScenario(BaseModel):
    """Force generation of a specific clinical scenario."""

    disease_id: str
    count: int = 1
    severity: str | None = None  # "mild" | "moderate" | "severe" — None = random
    archetype: str | None = None  # force specific archetype — None = random selection
    complications: list[str] = []  # force specific complications to occur
    patient_overrides: dict = {}  # override patient attributes: {"age": 82, "sex": "M", ...}
    # Issue #3392: a co-disease makes the admission a mixed one (condition_type "mixed").
    secondary_disease_id: str | None = None

    # PR3b-1 Task 7b: deterministically force one HAI event per matching device.
    # Shape: {"hai_type": "cauti", "onset_offset_days": 3,
    #         "organism_snomed": "112283007"}. None = use stochastic Poisson sampling.
    # hai_type must be in HAI_TYPES (validated by enrich_hai at consume time).
    force_hai_event: dict | None = None
    # Issue #3976: complications that fire on a stated day (the refactoring
    # corpus, tests/refactor_corpus/). Empty = the protocol's own draws only.
    force_complications: list[ForcedComplication] = []
    # Issue #4591: test-only stay knobs, read by ``run_forced`` alone (a
    # population run never sets them, so its output cannot depend on them).
    # ``force_death_day``: the person dies in hospital on that hospital day
    # (``run_forced`` hands the stay a population death date, the route of
    # Issue #3633; the mortality draw is made as before).
    force_death_day: int | None = Field(default=None, ge=1)
    # ``force_alive_through_day``: the stay includes that hospital day and the
    # patient is alive on it (no release before it, the stay ceiling past it,
    # a mortality draw that is made but ignored up to it).
    force_alive_through_day: int | None = Field(default=None, ge=1)


# --- AD-66 α-min-2c: Canonical Patient Profile fixture library ---

PATIENT_PROFILE_DIR: Path = Path(__file__).parent.parent.parent / "tests" / "fixtures" / "patient_profiles"


class PatientProfile(BaseModel):
    """Canonical patient scenario fixture for narrative regression testing (α-min-2c, AD-66).

    Loaded from tests/fixtures/patient_profiles/<name>.yaml. Transformed to
    ForcedScenario at CLI dispatch via .to_forced_scenario(). extends
    with LLM-specific fields (llm_seed, expected_sections, ...).
    """

    model_config = {"extra": "forbid"}

    # Identity
    profile_id: str

    # Simulation inputs
    disease_id: str
    country: SupportedCountry = "US"
    severity: Literal["mild", "moderate", "severe"] | None = None
    archetype: str | None = None
    count: int = 1
    random_seed: int = 42
    hospital_scale: Literal["small", "medium", "large"] = "medium"

    # Optional overrides
    patient_overrides: dict = {}
    force_hai_event: dict | None = None
    # NOTE (adv-1 F-1): `chronic_medications` and `time_range` were removed as
    # unwired fields — nothing consumed them (to_forced_scenario() omitted both,
    # CLI built SimulatorConfig without time_range), so declaring them defeated
    # the extra=forbid typo defense: a profile author setting them got a silent
    # no-op (PR-90 class). extra=forbid now rejects them loudly at load time.
    # should re-add them together WITH actual consumption.

    # Documentation
    description: str = ""
    clinical_notes: str = ""

    def to_forced_scenario(self) -> ForcedScenario:
        return ForcedScenario(
            disease_id=self.disease_id,
            count=self.count,
            severity=self.severity,
            archetype=self.archetype,
            patient_overrides=self.patient_overrides,
            force_hai_event=self.force_hai_event,
        )


def load_patient_profile(name_or_path: str) -> PatientProfile:
    """Resolve a patient profile by name or absolute path.

    - If ``name_or_path`` exists as a file → load directly.
    - Otherwise → resolve as ``tests/fixtures/patient_profiles/<name>.yaml``.

    Raises:
        FileNotFoundError: unresolvable name / missing file
        pydantic.ValidationError: schema mismatch (extra keys, wrong types, etc.)
        ValueError: profile_id does not match filename stem
    """
    import yaml

    p = Path(name_or_path)
    if not p.is_file():
        p = PATIENT_PROFILE_DIR / f"{name_or_path}.yaml"
        if not p.is_file():
            raise FileNotFoundError(
                f"patient profile not found: {name_or_path!r} (looked in {PATIENT_PROFILE_DIR} and as literal path)"
            )

    data = yaml.safe_load(p.read_text(encoding="utf-8"))
    profile = PatientProfile(**data)

    expected_stem = p.stem
    if profile.profile_id != expected_stem:
        raise ValueError(
            f"profile_id {profile.profile_id!r} does not match filename stem "
            f"{expected_stem!r} in {p} (silent-no-op defense)"
        )

    return profile


class SimulatorConfig(BaseModel):
    """Top-level simulation configuration (AD-19: preset + override)."""

    # Issue #2206: an unknown keyword (e.g. ``population=`` for
    # ``catchment_population``) must fail loudly, not run with defaults.
    model_config = {"extra": "forbid"}

    mode: str = "patient_record"
    country: str = "US"  # default: US (English). Use "JP" for Japanese.
    hospital_scale: str = "medium"
    disease_modules: list[str] = ["bacterial_pneumonia"]
    # None = use hospital's recommended_population (see hospital_operations.yaml).
    # Explicit int = honored as-is (Bug D fix: previously a `== 10_000` sentinel
    # silently replaced any explicit CLI value that happened to equal the old
    # argparse default, dropping user-requested population sizes).
    catchment_population: int | None = None
    random_seed: int = 42
    time_range: tuple[str, str] = ("2024-04-01", "2025-03-31")
    snapshot_date: str | None = None  # YYYY-MM-DD; ongoing inpatients have no discharge_datetime as of this date
    cif_format: str = "json"  # "json" | "msgpack" | "parquet"
    # (JP only, AD-54) Include Japanese insurance enrollment / 被保険者番号 (FHIR Coverage).
    # No effect for non-JP countries.
    jp_insurance_numbers: bool = True

    # (AD-56) Opt-in module enablement, e.g. {"billing": True, "device": False}.
    # Scales without adding one boolean per module. Query via module_enabled().
    modules: dict[str, bool] = {}

    llm: LLMServiceConfig = LLMServiceConfig()

    # Force specific scenarios (in addition to population-generated ones)
    forced_scenarios: list[ForcedScenario] = []

    @classmethod
    def preset(cls, name: str) -> SimulatorConfig:
        presets: dict[str, dict] = {
            "japan_medium": {
                "country": "JP",
                "hospital_scale": "medium",
                "catchment_population": 100_000,
            },
            "japan_small": {
                "country": "JP",
                "hospital_scale": "small",
                "catchment_population": 20_000,
            },
            "japan_large": {
                "country": "JP",
                "hospital_scale": "large",
                "catchment_population": 300_000,
            },
            "us_medium": {
                "country": "US",
                "hospital_scale": "medium",
                "catchment_population": 100_000,
            },
        }
        return cls(**presets[name])

    def module_enabled(self, name: str, default: bool = False) -> bool:
        """Whether an opt-in module is enabled (AD-56). See `modules`."""
        return self.modules.get(name, default)

    def override(self, overrides: dict) -> SimulatorConfig:
        """Return a copy of the configuration with `overrides` applied; a dotted key such as `llm.judgment.mode`
        sets a nested
        value."""
        data = self.model_dump()
        for key, value in overrides.items():
            # Support dot notation: "llm.judgment.mode" → nested update
            parts = key.split(".")
            target = data
            for part in parts[:-1]:
                target = target[part]
            target[parts[-1]] = value
        return SimulatorConfig(**data)
