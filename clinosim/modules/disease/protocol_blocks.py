"""Typed models of the nested blocks of a disease protocol (design section 6.5).

``DiseaseProtocol`` keeps exposing these blocks as the plain dicts and lists
they were written as (their readers use ``.get`` and key order), so the models
here only *check* a block: :func:`validate_blocks` validates every block of a
loaded protocol YAML against its model and raises naming the file and the key
path of every error, the form of
``clinical_course.complication_entry.validate_complication_entries`` (Issue
#4138). An unknown or misspelled key fails at any depth (``extra="forbid"``)
and a quoted number is a wrong type, not a value to coerce (``strict=True``; an
int is accepted where a float is expected). The validated copy is discarded:
no default is added to the dicts the simulation reads, so an absent key still
means the reader's fallback.

Optional keys default to ``None`` / empty only so a model can be built; the
protocol never uses these defaults.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, get_args

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    Strict,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)

from clinosim.codes.icd10 import is_icd10_shaped
from clinosim.modules.clinical_course.modifier_conditions import SEVERITY_MODIFIER_PREDICATES
from clinosim.modules.clinical_course.predicates import retired_name_hint
from clinosim.modules.order.permissive_hypertension import PermissiveHypertension
from clinosim.types.patient import ResumeWhen

__all__ = [
    "ALL_COUNTRIES_KEY",
    "ArchetypeModifier",
    "AdmissionLab",
    "AdmissionOrders",
    "ComplicationTreatment",
    "DiagnosticBlock",
    "DrugBlockSettings",
    "DrugEntry",
    "EscalationType",
    "FirstLineSelect",
    "DifferentialCandidate",
    "ExpectedLabDistributions",
    "MonitoringLab",
    "OrderProtocolsBlock",
    "SupportiveItem",
    "CourseArchetype",
    "OrderDayStep",
    "TreatmentDayStep",
    "TreatmentStart",
    "drugs_problems",
    "validate_course_archetype_blocks",
    "HoldResumeSpec",
    "IcdCodesBlock",
    "MedicationHoldSpec",
    "NormalBand",
    "OutcomeBenchmarks",
    "ImplantOption",
    "ProcedureAlternative",
    "ProcedureBlock",
    "ProcedureOverride",
    "SEVERITY_BLOCK",
    "SeverityBlock",
    "SeverityModifier",
    "WeightedCode",
    "block_problems",
    "validate_blocks",
]

Severity = Literal["mild", "moderate", "severe"]
Probability = Annotated[float, Field(ge=0.0, le=1.0)]


def _icd_shaped(code: str) -> str:
    if not is_icd10_shaped(code):
        raise ValueError(f"{code!r} is not an ICD-10 shaped code")
    return code


IcdCode = Annotated[str, AfterValidator(_icd_shaped)]
"""An ICD-10 / ICD-10-CM shaped code (``clinosim.codes.icd10.is_icd10_shaped``)."""


def _country_slots(scheme: Literal["code", "legacy_japan"]) -> frozenset[str]:
    from clinosim.countries import country_slot
    from clinosim.country_profile import supported_countries

    return frozenset(country_slot(c, scheme=scheme) for c in supported_countries())


def _legacy_slot_keys(value: dict[str, Any]) -> dict[str, Any]:
    """Keys are the disease-YAML country slots (``country_slot(..., scheme="legacy_japan")``:
    ``japan`` / ``us``); any other key is read by no one."""
    unknown = sorted(set(value) - _country_slots("legacy_japan"))
    if unknown:
        raise ValueError(f"unknown country slot(s) {unknown}; expected {sorted(_country_slots('legacy_japan'))}")
    return value


def _code_slot_keys(value: dict[str, Any]) -> dict[str, Any]:
    """Keys are the lower-case country codes (``country_slot(...)``: ``jp`` / ``us``)."""
    unknown = sorted(set(value) - _country_slots("code"))
    if unknown:
        raise ValueError(f"unknown country slot(s) {unknown}; expected {sorted(_country_slots('code'))}")
    return value


# --- icd_codes (Issue #4491) ---


class IcdVariant(BaseModel):
    """One ``icd_codes.variants`` entry: a code the stay may be coded with and
    its relative weight (``simulator.injury_coding.stay_primary_code`` draws by
    the weights when ``sample_variants`` is set; they need not sum to one)."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    code: IcdCode
    probability: float = Field(ge=0.0)


class IcdCodesBlock(BaseModel):
    """``icd_codes``: the primary code of the disease, its variants, the codes
    the discharge diagnosis may be refined to (``diagnosis.engine``), the code
    taken for a patient with a chronic condition of a prefix
    (``by_chronic_prefix``), and whether the variant is drawn per stay."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    primary: IcdCode
    variants: list[IcdVariant] = []
    discharge_refinements: list[IcdCode] = []
    by_chronic_prefix: dict[IcdCode, IcdCode] = {}
    sample_variants: bool = False


# --- target_los (Issue #4491) ---


class NormalBand(BaseModel):
    """A value drawn normal around ``mean`` with ``sd``, within ``[min, max]``."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    mean: float
    sd: float = Field(ge=0.0)
    min: float
    max: float

    @model_validator(mode="after")
    def _ordered(self) -> NormalBand:
        if not self.min <= self.mean <= self.max:
            raise ValueError(f"needs min <= mean <= max, got {self.min} / {self.mean} / {self.max}")
        return self


TargetLosBlock = Annotated[dict[str, dict[Severity, NormalBand]], AfterValidator(_legacy_slot_keys)]
"""``target_los``: per country slot and severity, the length of stay in days
(``disease.localization.target_los_config``)."""


# --- outcome_benchmarks (Issue #4491) ---


class OutcomeBenchmarks(BaseModel):
    """One country's ``outcome_benchmarks``: the in-hospital mortality and the
    30-day readmission rate the simulator reads (Issue #4483 moved the other
    targets under ``planned:``)."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    in_hospital_mortality: Probability
    thirty_day_readmission: Probability


OutcomeBenchmarksBlock = Annotated[dict[str, OutcomeBenchmarks], AfterValidator(_legacy_slot_keys)]


# --- procedure (Issue #4491) ---


class TimeToSurgery(BaseModel):
    """``procedure.time_to_surgery.<slot>``: hours from admission to incision
    (``procedure.engine._hours_to_surgery``)."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    mean_hours: float = Field(gt=0.0)
    sd_hours: float = Field(ge=0.0)
    note: str | None = None


def _catalog_procedure_type(value: str | None) -> str | None:
    """An operation is named by its id in the procedure catalog (``codes/data/clinosim-procedure-catalog.yaml``),
    which gives its name in each language; a description is not an id."""
    from clinosim.codes.procedures import catalog_procedure_types

    if value is not None and value not in catalog_procedure_types():
        raise ValueError(
            f"procedure type {value!r} is not an id of the procedure catalog "
            "(codes/data/clinosim-procedure-catalog.yaml); add it there with its names"
        )
    return value


class ProcedureOverride(BaseModel):
    """The keys of an operation: the protocol's own ``procedure`` and an
    operation of ``procedure.by_diagnosis``, which ``procedure.engine.simulate_surgery``
    merges over it."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    type: Annotated[str | None, AfterValidator(_catalog_procedure_type)] = None
    procedure_code_jp: str | None = None
    procedure_code_us: str | None = None
    # A key of the procedure code maps (``locale/<cc>/code_mapping_procedure.yaml``)
    # that names the codes instead of ``procedure_code_jp`` / ``_us``.
    procedure_mapping_key: str | None = None
    typical_duration_minutes: NormalBand | None = None
    # What the operation may be done under. A closed list, so a file cannot
    # name a type that ``simulate_surgery`` does not generate (Issue #5196).
    anesthesia: Literal["general", "spinal or general", "regional (brachial plexus block) or general"] | None = None
    # Share done under regional anesthesia; stated exactly where ``anesthesia`` allows it.
    regional_anesthesia_probability: Probability | None = None
    estimated_blood_loss_ml: NormalBand | None = None
    # Operative-day pain floor (Issue #2080).
    postoperative_pain_level: Probability | None = None
    # The approach, or a map from the procedure type to its approach.
    approach: str | dict[str, str] | None = None
    implants: list[str] | None = None
    time_to_surgery: Annotated[dict[str, TimeToSurgery], AfterValidator(_legacy_slot_keys)] | None = None

    @model_validator(mode="after")
    def _share_where_regional(self) -> ProcedureOverride:
        if (self.anesthesia or "").startswith("regional") != (self.regional_anesthesia_probability is not None):
            raise ValueError("regional_anesthesia_probability is stated exactly when anesthesia allows regional")
        return self


NoSurgery = Literal["none"]
"""An operation written as ``none``: the diagnosis (or its severity) is not
operated on (``simulator.injury_coding.NO_SURGERY``)."""


class ProcedureBySeverity(BaseModel):
    """A ``procedure.by_diagnosis`` entry that depends on the severity."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    by_severity: dict[Severity, ProcedureOverride | NoSurgery]


def _one_draw_weights(options: list[Any]) -> list[Any]:
    """Every option but the last states its ``probability`` and the last takes
    the rest, so one ``rng.random()`` draw picks an option
    (``procedure.engine.sample_by_probability``)."""
    if len(options) < 2:
        raise ValueError("needs at least two options")
    if any(o.probability is None for o in options[:-1]) or options[-1].probability is not None:
        raise ValueError("every option but the last states a probability; the last takes the rest")
    if sum(o.probability for o in options[:-1]) > 1.0:
        raise ValueError("the probabilities sum to more than 1")
    return options


class ImplantOption(BaseModel):
    """One implant of ``implant_choice``."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    implant: str = Field(min_length=1)
    probability: Probability | None = None


class ProcedureAlternative(BaseModel):
    """One operation of ``procedure.alternatives`` (Issue #4501): its type, the
    key of its codes in the procedure code maps, and its implants (a fixed list
    or a second draw among ``implant_choice``)."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    type: Annotated[str, AfterValidator(_catalog_procedure_type)]
    probability: Probability | None = None
    procedure_mapping_key: str = Field(min_length=1)
    implants: list[str] | None = None
    implant_choice: Annotated[list[ImplantOption], AfterValidator(_one_draw_weights)] | None = None

    @model_validator(mode="after")
    def _one_implant_source(self) -> ProcedureAlternative:
        if self.implants is not None and self.implant_choice is not None:
            raise ValueError("an alternative states implants or implant_choice, not both")
        return self


class ProcedureBlock(ProcedureOverride):
    """``procedure``: the protocol's operation and, per sampled diagnosis code,
    a different operation or none (Issue #3258, ``simulator.injury_coding.surgery_for_diagnosis``).
    ``alternatives``: operations of which one is drawn per stay (Issue #4501,
    ``procedure.engine.simulate_surgery``)."""

    by_diagnosis: dict[IcdCode, ProcedureOverride | NoSurgery | ProcedureBySeverity] = {}
    alternatives: Annotated[list[ProcedureAlternative], AfterValidator(_one_draw_weights)] | None = None


# --- external_cause / secondary_diagnosis (Issue #4491) ---


class WeightedCode(BaseModel):
    """A code drawn with a relative weight (``determinism.sha_weighted_choice``)."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    code: IcdCode
    weight: float = Field(gt=0.0)


ExternalCauseBlock = Annotated[dict[str, list[WeightedCode]], AfterValidator(_code_slot_keys)]
"""``external_cause``: per country (lower-case code, the slot
``simulator.injury_coding.external_cause_code`` reads) the weighted
external-cause codes of an injury admission."""


# --- severity (Issue #4492) ---


class SeverityModifier(BaseModel):
    """One ``severity.modifiers`` entry: while the person condition holds
    (a name of ``clinical_course.modifier_conditions.SEVERITY_MODIFIER_PREDICATES``),
    the probability of each named category is multiplied
    (``disease.severity._apply_modifiers``)."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    condition: str
    mild_multiplier: float | None = Field(default=None, gt=0.0)
    moderate_multiplier: float | None = Field(default=None, gt=0.0)
    severe_multiplier: float | None = Field(default=None, gt=0.0)
    note: str | None = None

    @field_validator("condition")
    @classmethod
    def _registered(cls, condition: str) -> str:
        if SEVERITY_MODIFIER_PREDICATES.resolve(condition) is None:
            raise ValueError(
                f"unknown severity modifier condition {condition!r}{retired_name_hint(condition)} (register it in "
                "clinical_course/modifier_conditions.py, as planned when it cannot be evaluated yet)"
            )
        return condition


class SeverityBlock(BaseModel):
    """``severity``: the weights of the three categories (all present, none
    negative, a positive sum; ``disease.severity.sample_severity`` normalizes
    them) and the condition-based modifiers."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    distribution: dict[Severity, float]
    modifiers: list[SeverityModifier] = []

    @field_validator("distribution")
    @classmethod
    def _three_weights(cls, distribution: dict[str, float]) -> dict[str, float]:
        missing = [c for c in get_args(Severity) if c not in distribution]
        if missing:
            raise ValueError(f"missing {missing}")
        weights = [float(distribution[c]) for c in get_args(Severity)]
        if any(w < 0 for w in weights):
            raise ValueError(f"negative weight {weights}")
        if sum(weights) <= 0:
            raise ValueError("sums to 0")
        return distribution


SEVERITY_BLOCK: TypeAdapter[SeverityBlock] = TypeAdapter(SeverityBlock)
"""The severity check of ``disease.severity._validate_severity_block``."""


# --- course_archetypes / archetype_modifiers (Issue #4493) ---

ALL_COUNTRIES_KEY = "all"
"""Key of a ``treatment_modifications.day_N.start`` block whose entries apply
to every country (Issue #3325)."""

DayKey = Annotated[str, Field(pattern=r"^day_\d+$")]
"""A day step of an archetype, ``day_<n>`` (``n`` = the stay day the daily loop matches)."""


class OrderDayStep(BaseModel):
    """``order_modifications.day_N``: the workup the archetype adds that day
    (``simulator.daily_loop._add_archetype_workup``)."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    add_labs: list[str] = []
    add_imaging: list[str] = []


class TreatmentStart(BaseModel):
    """One entry of ``treatment_modifications.day_N.start.<slot>``: a drug
    (``drug_id`` with its ``dose``) or a procedure (``procedure`` with its
    ``detail``) started that day (``simulator.daily_loop._start_archetype_treatments``)."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    drug_id: str | None = None
    dose: str | None = None
    # The written dose range, kept by ``order.dose_range`` when it resolves ``dose`` (Issue #3265).
    titration_range: str | None = None
    indication: str | None = None
    # The start changes the dose of the running order of the drug (Issue #4302).
    adjusts_active: bool | None = None
    procedure: str | None = None
    detail: str | None = None
    # Issue #4718: the days the started antibiotic lasts after the operation, by severity.
    course_after_source_control_days: dict[Severity, Annotated[int, Field(ge=0)]] | None = None


def _start_slot_keys(value: dict[str, Any]) -> dict[str, Any]:
    """A start block is keyed by a country slot or ``all``; any other key would
    start nothing (Issue #3325: the sepsis shock starts sat under a key the
    daily loop did not read)."""
    allowed = {ALL_COUNTRIES_KEY, *_country_slots("legacy_japan")}
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise ValueError(f"start blocks must be keyed by {sorted(allowed)}; unread keys: {unknown}")
    return value


class ComplicationTreatment(BaseModel):
    """``treatment_modifications.day_N.complication_treatment`` (Issue #4302):
    the complication treated that day and a non-empty list of its treatment
    actions. That each action is a ``treatment_actions`` key of
    ``complication_actions.yaml`` is checked by the daily loop when it runs one
    and by a guard test over every protocol."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    complication: str
    actions: list[str] = Field(min_length=1)


class TreatmentDayStep(BaseModel):
    """``treatment_modifications.day_N``: the treatments the archetype starts
    and stops that day."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    start: Annotated[dict[str, list[TreatmentStart]], AfterValidator(_start_slot_keys)] = {}
    stop: list[str] = []
    # The stop action the ``stop`` list is (Issue #4429), a ``stop_actions`` key
    # of ``complication_actions.yaml`` (checked by the daily loop and a guard test).
    stop_action: str | None = Field(default=None, min_length=1)
    complication_treatment: ComplicationTreatment | None = None

    @model_validator(mode="after")
    def _stop_action_names_a_stop(self) -> TreatmentDayStep:
        if self.stop_action is not None and not self.stop:
            raise ValueError("a stop_action names one stop action key beside a non-empty `stop` list")
        return self


class CourseArchetype(BaseModel):
    """One ``course_archetypes.<name>`` entry. The archetype's weight
    (``sample_archetype`` normalizes the weights, so they need not sum to one,
    and an absent one is its default), its trajectory (state variable -> day ->
    delta; the variable names are checked by
    ``clinical_course.engine.validate_course_archetypes``) and its day steps.

    Not built on the fallback archetype model of ``clinical_course.engine``: that
    one requires the weight and a non-empty trajectory keyed by whole days, while
    a disease trajectory has half-day points (diabetic ketoacidosis) and a
    constructed protocol may leave both out."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    probability: Probability | None = None
    description: str | None = None
    trajectory: dict[str, dict[Annotated[float, Field(ge=0.0)], float]] = {}
    order_modifications: dict[DayKey, OrderDayStep] = {}
    treatment_modifications: dict[DayKey, TreatmentDayStep] = {}


class ArchetypeModifier(BaseModel):
    """One ``archetype_modifiers`` entry: while the condition holds, ``effect``
    adds its delta to each named archetype's weight
    (``clinical_course.engine._apply_archetype_modifiers``). The condition (a
    name of ``ARCHETYPE_MODIFIER_PREDICATES``) and the archetype names are
    checked by ``clinical_course.engine.validate_archetype_modifiers``."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    condition: str
    effect: dict[str, float]
    note: str | None = None


_COURSE_ARCHETYPES: TypeAdapter[dict[str, CourseArchetype]] = TypeAdapter(dict[str, CourseArchetype])
_ARCHETYPE_MODIFIERS: TypeAdapter[list[ArchetypeModifier]] = TypeAdapter(list[ArchetypeModifier])


def validate_course_archetype_blocks(
    disease_id: str, course_archetypes: dict[str, Any], archetype_modifiers: list[dict[str, Any]], *, source: str = ""
) -> None:
    """Fail loud on a ``course_archetypes`` or ``archetype_modifiers`` block of
    ``disease_id`` that its model rejects, naming the file (``source``, default
    the disease's reference YAML) and the key path. Called by
    ``DiseaseProtocol`` itself, so every constructed protocol is checked (Issue
    #2566); the blocks are only read."""
    problems = block_problems("course_archetypes", _COURSE_ARCHETYPES, course_archetypes)
    problems += block_problems("archetype_modifiers", _ARCHETYPE_MODIFIERS, archetype_modifiers)
    if problems:
        if not source:
            from clinosim.modules.disease.reference_ids import disease_yaml_path

            source = disease_yaml_path(disease_id).name
        raise ValueError(f"{source}: invalid protocol blocks: " + "; ".join(problems))


# --- order_protocols (Issue #4494) ---


class AdmissionLab(BaseModel):
    """One ``order_protocols.admission_orders.labs`` / ``.imaging`` entry, and
    one ``daily_monitoring.labs`` entry without ``frequency``: the test, its
    urgency and the probability it is ordered (``order.engine``)."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    test: str = Field(min_length=1)
    urgency: str | None = None
    probability: Probability | None = None
    # Free text for the reader of the YAML (no code evaluates it).
    condition: str | None = None
    note: str | None = None


class MonitoringLab(AdmissionLab):
    """One ``order_protocols.daily_monitoring.labs`` entry
    (``order.engine.place_daily_monitoring_orders``)."""

    # ``daily`` (also when absent): the lab is ordered each day, thinned by the country's lab frequency
    # multiplier. ``every_3_days``: every third day. Any other text (``q6h_first_24h_then_daily``, ``POD1``)
    # is ordered each day without thinning; its wording is a note for the reader
    # (``order.engine.place_daily_lab_orders``).
    frequency: str | None = None


def _supportive_type(value: str) -> str:
    """A supportive order type in its one spelling (``order.engine.validate_supportive_type``)."""
    from clinosim.modules.order.engine import validate_supportive_type

    return validate_supportive_type(value)


class SupportiveItem(BaseModel):
    """One ``order_protocols.admission_orders.supportive`` entry: an order named
    ``"<type>: <detail>"`` (a fluid medication by its ``<detail>`` alone;
    ``order.engine``), its drug through ``drug_id`` (Issue #4398), the authored
    instruction text and, for an acute stroke, the permissive-hypertension
    limits (``order.permissive_hypertension``)."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    type: Annotated[str, Field(min_length=1), AfterValidator(_supportive_type)]
    detail: str
    drug_id: str | None = None
    # The regimen of an ``IV_fluid`` line (a key of ``maintenance_iv_fluid.yaml``
    # ``fluid_regimens``; checked at load by ``protocol._validate_supportive_drug_identity``),
    # which the maintenance-fluid stop rule reads (Issue #4398).
    regimen: str | None = None
    # The cadence of a line whose detail states none: a titrated infusion with no
    # rate ("NS ... titrate to SBP 80-90 mmHg") is ``continuous``, not a few
    # bag changes a day. A token of ``codes/data/frequency-tokens.yaml``, checked
    # at load (Issue #4335).
    frequency: str | None = None
    # The written dose range, kept by ``order.dose_range`` when it resolves the detail (Issue #3265).
    titration_range: str | None = None
    # The instruction as a language map (``{en, ja}``, Issue #2508).
    dose_text: dict[str, str] | None = None
    # The detail per country (lower-case code, Issue #1323), in place of ``detail``.
    locale_detail: Annotated[dict[str, str], AfterValidator(_code_slot_keys)] | None = None
    permissive_hypertension: PermissiveHypertension | None = None
    probability: Probability | None = None


class AdmissionOrders(BaseModel):
    """``order_protocols.admission_orders`` (Issue #4484 moved the items the
    order engine does not place under ``planned:``)."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    labs: list[AdmissionLab] = []
    imaging: list[AdmissionLab] = []
    supportive: list[SupportiveItem] = []


class DailyMonitoring(BaseModel):
    """``order_protocols.daily_monitoring``: only ``labs`` is read."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    labs: list[MonitoringLab] = []


class OrderProtocolsBlock(BaseModel):
    """``order_protocols``: the admission orders and the daily monitoring labs."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    admission_orders: AdmissionOrders | None = None
    daily_monitoring: DailyMonitoring | None = None


# --- diagnostic / likelihood_ratios / expected_lab_distributions (Issue #4494) ---


class DifferentialCandidate(BaseModel):
    """One ``diagnostic.differential`` entry: a candidate diagnosis and its
    prior (``diagnosis.engine.initialize_differential``)."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    disease: str = Field(min_length=1)
    icd_code: IcdCode
    name: str
    prior: Probability


class LikelihoodRatioPair(BaseModel):
    """The likelihood ratios of a finding for one candidate, in
    ``diagnostic.likelihood_ratios`` (``diagnosis.engine.update_differential``)."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    pos: float = Field(gt=0.0)
    neg: float = Field(gt=0.0)


class LikelihoodRatioLongPair(BaseModel):
    """The likelihood ratios of a finding for one candidate, in the top-level
    ``likelihood_ratios`` table."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    positive_lr: float = Field(gt=0.0, alias="positive_LR")
    negative_lr: float = Field(gt=0.0, alias="negative_LR")


def _only_note_is_text(value: dict[str, Any]) -> dict[str, Any]:
    """A finding maps candidate diagnoses to their ratios; a text is a ``note``."""
    texts = sorted(k for k, v in value.items() if isinstance(v, str) and k != "note")
    if texts:
        raise ValueError(f"only `note` is text; candidates {texts} need their likelihood ratios")
    if not isinstance(value.get("note", ""), str):
        raise ValueError("`note` is text")
    return value


FindingRatios = Annotated[dict[str, LikelihoodRatioPair | str], AfterValidator(_only_note_is_text)]
FindingLongRatios = Annotated[dict[str, LikelihoodRatioLongPair | str], AfterValidator(_only_note_is_text)]

ProgressionStep = Annotated[tuple[Annotated[Probability, Strict()], IcdCode], Field(strict=False)]
"""``[threshold, ICD code]``: the code the working diagnosis is coded with once
the candidate's probability reaches the threshold (a YAML list, hence the
non-strict tuple of strict items). The name of the code is not written: it is
read from the code system at use, as for ``builtin_differentials.yaml`` (Issue
#4951 keeps text of an upstream file out of clinosim's own files)."""


class DiagnosticBlock(BaseModel):
    """``diagnostic``: how hard the diagnosis is (``simulator.daily_loop``), the
    differential, the coding progression of the working diagnosis
    (``simulator.inpatient``) and the likelihood ratios read in preference to
    the top-level table."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    diagnostic_difficulty: Probability | None = None
    differential: list[DifferentialCandidate] = []
    # Not read: the code default applies (a separate issue decides whether to read it).
    confirmation_threshold: Probability | None = None
    diagnosis_progression: dict[str, list[ProgressionStep]] = {}
    likelihood_ratios: dict[str, FindingRatios] = {}


class ExpectedLabDistributions(BaseModel):
    """``expected_lab_distributions``: the names of the key admission labs
    (Issue #4483; the distributions are under ``planned:``)."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    admission: list[str] = []


# --- drugs (Issue #4495) ---

EscalationType = Literal["medication", "procedure"]
"""``type`` of a drug entry (Issue #460): a medication or a procedure order
(``order.treatment_classifier.classify_escalation_treatment``)."""

FirstLineSelect = Literal["all", "one_of"]
"""``drugs.first_line.select`` (Issue #3274): every entry is ordered, or the
entries are alternatives in order of preference."""

RenalAdjustmentKey = Annotated[str, Field(pattern=r"^eGFR_(below_\d+|\d+_\d+)$")]
"""A clearance band of ``renal_adjustment`` (``eGFR_below_<n>`` or
``eGFR_<low>_<high>``, the two forms ``clinical_course.complication_actions.renal_decision``
reads); any other key would never apply."""


class StartDose(BaseModel):
    """``start_dose`` of a ``discharge_oral`` entry (Issues #3461, #3462): a
    structured dose, or ``{rule: <name>}`` of ``insulin_initiation.yaml``
    (the combinations are checked by ``_validate_discharge_dose_schema``)."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    dose: str | None = None
    route: str | None = None
    frequency: str | None = None
    rule: str | None = None


class ReperfusionEligibility(BaseModel):
    """``eligibility`` of an acute reperfusion entry: the time window and the
    contraindications (free text). No code reads it."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    time_window_hours: float = Field(gt=0.0)
    contraindications: list[str] = []


class DoseStep(BaseModel):
    """One step of a ``DoseSchedule``: the dose text of the step (its own
    frequency) and the day it ends (``until_day``; the last step may omit it)."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    dose: str = Field(min_length=1)
    until_day: int | None = Field(default=None, gt=0)


class DoseSchedule(BaseModel):
    """The ``schedule`` of a ``drugs.first_line`` entry (Issue #4048): the drug
    is given in steps, each with its own dose text, one after the other
    (``order.dose_steps``). ``until_day`` of a step is a day count from the day
    the order starts, on the stated ``clock`` (ADR AD-73): ``calendar`` (the
    default) counts hospital days; ``course`` counts days of the authored
    clinical course, which the stay runs ``course_time_scale`` times faster,
    so a step-down tied to clinical response follows the course of the stay.
    A step without ``until_day`` is the last and runs to the end of the stay; a
    last step with one ends the drug there."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    clock: Literal["calendar", "course"] = "calendar"
    steps: list[DoseStep] = Field(min_length=1)

    @model_validator(mode="after")
    def _ordered_steps(self) -> DoseSchedule:
        days = [s.until_day for s in self.steps]
        if any(d is None for d in days[:-1]):
            raise ValueError("only the last step of a schedule may omit until_day")
        stated = [d for d in days if d is not None]
        if stated != sorted(set(stated)):
            raise ValueError("until_day must increase from step to step")
        return self


class DrugEntry(BaseModel):
    """One entry of a drug block's country list: a catalog drug (``drug_id``),
    a procedure or a blood product, with the keys the order engine, the
    discharge prescription, the complication regimens and the localization
    read. The rules across keys (route and duration fallbacks, step-down,
    discharge dose schema, escalation type signal, localized-dose typos,
    name-only drugs) are the validators of ``disease/protocol.py``, which run
    before this model at load and keep their messages."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    drug_id: str | None = None
    # The legacy name key (``codes.drugs.protocol_drug_name`` reads it when no
    # ``drug_id`` resolves); a shipped protocol names every drug by ``drug_id``.
    drug_name: str | None = None
    procedure: str | None = None
    # Not read: a transfusion block has no reader.
    blood_product: str | None = None
    type: EscalationType | None = None
    dose: str | None = None
    # The written dose range, kept by ``order.dose_range`` when it resolves ``dose`` (Issue #3265).
    titration_range: str | None = None
    route: str | None = None
    frequency: str | None = None
    duration_days: int | None = Field(default=None, gt=0)
    # Issue #5261: a surgical prophylaxis dose. The entry is one dose, given this many minutes before the
    # incision of the stay's operation (``medication_pipeline.time_pre_incision_doses``), not a daily drug.
    pre_incision_minutes: int | None = Field(default=None, gt=0)
    # Issue #4762: ``acute`` on a ``discharge_oral`` entry states a bounded course (a prophylaxis or a
    # treatment phase that ends with its ``duration_days``, whatever its length): it is not carried into
    # the home medications and is not renewed (``simulator.helpers.is_finite_course``).
    course: Literal["acute"] | None = None
    loading_dose: str | None = None
    # The authored instruction and the note an order states, as language maps.
    dose_text: dict[str, str] | None = None
    instruction: dict[str, str] | None = None
    indication: str | None = None
    probability: Probability | None = None
    drug_class: str | None = None
    min_age: int | None = Field(default=None, ge=0)
    max_age: int | None = Field(default=None, ge=0)
    renal_adjustment: dict[RenalAdjustmentKey, str] | None = None
    home_dose: Literal["resume"] | None = None
    start_dose: StartDose | None = None
    step_down: str | None = None
    # Issue #4048: the drug is given in steps (a step-down over the stay).
    schedule: DoseSchedule | None = None
    # Issue #4112: the criteria set that ends the IV course early (antibiotic_step_down.yaml), and an
    # IV antibiotic that ends with it without an oral drug of its own.
    step_down_criteria: str | None = None
    stop_with_step_down: bool | None = None
    # Issue #4718: the days the course lasts after the operation, by severity (0: around the operation
    # only; ``order.source_control_course``); on a ``discharge_oral`` entry, the severities it is
    # prescribed for, and whether it continues that course for the days it has left.
    course_after_source_control_days: dict[Severity, Annotated[int, Field(ge=0)]] | None = None
    only_if_severity: list[Severity] | None = None
    source_control_course: bool | None = None
    dapt_addon: bool | None = None
    # Issue #4876: the regimen of a fluid entry (``maintenance_iv_fluid.yaml`` ``fluid_regimens``; a
    # ``challenge`` ends by the record, ``crystalloid_course.yaml``), carried by its order as ``fluid_regimen``.
    regimen: str | None = None
    # Issues #4895, #4896: hours the fluid order runs from its start (``course_hours``; else the regimen's
    # limit in ``crystalloid_course.yaml``) and hours its start is delayed (a later step of a titration).
    course_hours: float | None = Field(default=None, gt=0)
    start_after_hours: float | None = Field(default=None, gt=0)
    # Issue #4887: the entry is ordered only for a patient the named rule holds for
    # (``order.volume_gated_orders``): not at admission but on the first day the record shows it.
    only_if: str | None = None
    # Not read (reported for a follow-up): free-text conditions and thresholds,
    # the reperfusion eligibility.
    condition: str | None = None
    threshold: str | None = None
    # Documentation of the entry only. What keeps a drug from a pregnant patient is the class rules of
    # ``drug_safety/reference_data/pregnancy_contraindications.yaml`` (Issue #5083), which every order and
    # prescription path applies; a test checks that no entry of a ruled-out class is marked safe.
    pregnancy_safe: bool | None = None
    eligibility: ReperfusionEligibility | None = None
    # Not read: an RxNorm code comes from the drug catalog. The legacy markers
    # ``procedure`` / ``N/A`` are rejected by ``_validate_escalation_type_signal``.
    code_rxnorm: str | None = None
    note: str | None = None

    @field_validator("only_if")
    @classmethod
    def _only_if_is_a_known_gate(cls, value: str | None) -> str | None:
        from clinosim.modules.order.volume_gated_orders import load_volume_gate_rules

        if value is not None and value not in load_volume_gate_rules().gates:
            raise ValueError(f"only_if {value!r} is not one of {list(load_volume_gate_rules().gates)}")
        return value

    @field_validator("regimen")
    @classmethod
    def _regimen_is_a_fluid_regimen(cls, value: str | None) -> str | None:
        from clinosim.modules.order.maintenance_iv_fluid import load_maintenance_iv_fluid_rules

        if value is not None and value not in load_maintenance_iv_fluid_rules().fluid_regimens:
            raise ValueError(
                f"regimen {value!r} is not one of {list(load_maintenance_iv_fluid_rules().fluid_regimens)}"
            )
        return value


class DrugBlockSettings(BaseModel):
    """The keys of a drug block beside its country lists."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    # The indication an alternative block serves (``alternatives_by_indication``).
    indication_tag: str | None = Field(default=None, alias="_indication_tag")
    # The block's entries are continued on the discharge prescription (``simulator.discharge_rx``).
    continue_at_discharge: bool | None = None
    # At most one entry of each class is given (``modules._shared.sample_with_exclusive_classes``).
    exclusive_classes: list[str] = []
    select: FirstLineSelect | None = None
    # Not read (reported for a follow-up).
    indication: str | None = None
    start_timing: str | None = None


_DRUG_ENTRIES: TypeAdapter[list[DrugEntry]] = TypeAdapter(list[DrugEntry])
_DRUG_BLOCK_SETTINGS: TypeAdapter[DrugBlockSettings] = TypeAdapter(DrugBlockSettings)


def drugs_problems(drugs: Any) -> list[str]:
    """``<key path>: <message>`` of every error of a protocol's ``drugs``: each
    block is a list of entries, or a mapping of country lists (keyed by the
    disease-YAML country slots) beside the block settings."""
    if not isinstance(drugs, dict):
        return [f"drugs: a mapping of drug blocks, got {type(drugs).__name__}"]
    slots = _country_slots("legacy_japan")
    problems: list[str] = []
    for name, block in drugs.items():
        path = f"drugs.{name}"
        if isinstance(block, list):
            problems += block_problems(path, _DRUG_ENTRIES, block)
        elif isinstance(block, dict):
            for slot in sorted(slots & set(block)):
                problems += block_problems(f"{path}.{slot}", _DRUG_ENTRIES, block[slot])
            settings = {key: value for key, value in block.items() if key not in slots}
            problems += block_problems(path, _DRUG_BLOCK_SETTINGS, settings)
        else:
            problems.append(f"{path}: a drug block is a list of entries or a mapping of country lists")
    return problems


# --- medication_holds (Issue #4288, moved here by Issue #4491) ---


class HoldResumeSpec(BaseModel):
    """``resume`` of a ``medication_holds`` entry (Issue #4288): a home drug
    the entry held at discharge is restarted at the first outpatient visit at
    least ``after_days`` after the first day of the stay, for a patient with a
    chronic condition of the ``indication`` group (``codes/data/valuesets.yaml``,
    a patient condition group). Read by
    ``disease.discharge_holds.resumption_due``.

    Issue #4350: a rule on renal recovery instead of a number of days, ``when``
    (``types.patient.ResumeWhen``): ``renal_recovered`` restarts the drug at a
    visit whose creatinine no longer meets the acute kidney injury definition
    against the stay's baseline (``renal.aki_response.renal_recovered``);
    ``never`` keeps it stopped. A rule is either ``after_days`` with
    ``indication`` or ``when``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    after_days: int | None = Field(default=None, gt=0)
    indication: str | None = Field(default=None, min_length=1)
    when: ResumeWhen | None = None

    @model_validator(mode="after")
    def _indication_is_a_patient_condition_group(self) -> HoldResumeSpec:
        from clinosim.codes.valuesets import patient_condition_names

        if self.indication is not None and self.indication not in patient_condition_names():
            raise ValueError(f"resume.indication {self.indication!r} is not a patient condition group")
        return self

    @model_validator(mode="after")
    def _one_kind_of_rule(self) -> HoldResumeSpec:
        timed = self.after_days is not None and self.indication is not None
        partial = (self.after_days is None) != (self.indication is None)
        if partial or timed == (self.when is not None):
            raise ValueError("a resume rule is either after_days with indication, or when")
        return self


class MedicationHoldSpec(BaseModel):
    """One ``medication_holds`` entry of a protocol: the drugs held on
    admission (and at discharge with ``applies_at_discharge``), the reason,
    and, for a discharge hold, an optional ``resume`` rule (Issue #4288). The
    protocol keeps the entries as the plain dicts its readers use; each one is
    validated against this model at load."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    drugs: list[str] = Field(min_length=1)
    reason: str = Field(min_length=1)
    applies_at_discharge: bool = False
    resume: HoldResumeSpec | None = None

    @model_validator(mode="after")
    def _resume_needs_a_discharge_hold(self) -> MedicationHoldSpec:
        if self.resume is not None and not self.applies_at_discharge:
            raise ValueError("a medication hold with a resume rule must apply at discharge")
        return self


# --- validation ---

_BLOCKS: dict[str, TypeAdapter[Any]] = {
    "icd_codes": TypeAdapter(IcdCodesBlock),
    "target_los": TypeAdapter(TargetLosBlock),
    "outcome_benchmarks": TypeAdapter(OutcomeBenchmarksBlock),
    "procedure": TypeAdapter(ProcedureBlock),
    "external_cause": TypeAdapter(ExternalCauseBlock),
    "secondary_diagnosis": TypeAdapter(list[WeightedCode]),
    "medication_holds": TypeAdapter(list[MedicationHoldSpec]),
    "order_protocols": TypeAdapter(OrderProtocolsBlock),
    "diagnostic": TypeAdapter(DiagnosticBlock),
    "likelihood_ratios": TypeAdapter(dict[str, FindingLongRatios]),
    "expected_lab_distributions": TypeAdapter(ExpectedLabDistributions),
}
"""The protocol blocks :func:`validate_blocks` checks, by top-level key."""


def _key_path(block: str, loc: tuple[int | str, ...]) -> str:
    path = block
    for part in loc:
        path += f"[{part}]" if isinstance(part, int) else f".{part}"
    return path


def block_problems(block: str, adapter: TypeAdapter[Any], value: Any) -> list[str]:
    """``<key path>: <message>`` of every error of ``value`` (the protocol's
    ``block``) against ``adapter``; empty when it validates. A message raised by
    a validator is given without pydantic's ``Value error,`` prefix."""
    try:
        adapter.validate_python(value)
    except ValidationError as exc:
        problems = []
        for error in exc.errors():
            cause = (error.get("ctx") or {}).get("error")
            message = str(cause) if error["type"] == "value_error" and cause is not None else error["msg"]
            problems.append(f"{_key_path(block, tuple(error['loc']))}: {message}")
        return problems
    return []


def validate_blocks(disease_id: str, data: dict[str, Any], *, source: str = "") -> None:
    """Fail loud on a block of the protocol YAML ``data`` of ``disease_id`` that
    its model rejects, naming the file (``source``, default the disease's
    reference YAML) and the key path of every error. ``data`` is only read; an
    absent block is not checked (the protocol's default applies)."""
    problems: list[str] = []
    for block, adapter in _BLOCKS.items():
        if block in data:
            problems += block_problems(block, adapter, data[block])
    if "drugs" in data:
        problems += drugs_problems(data["drugs"])
    if problems:
        if not source:
            from clinosim.modules.disease.reference_ids import disease_yaml_path

            source = disease_yaml_path(disease_id).name
        raise ValueError(f"{source}: invalid protocol blocks: " + "; ".join(problems))
