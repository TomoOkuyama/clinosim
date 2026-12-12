"""Names the HL7 v2 and v3 code values used on the Encounter resource (admit source, discharge
disposition and priority) so the code does not repeat bare string literals. The values appear in
the Encounter records of the generated FHIR output.

These codes were bare string literals across the simulator and the FHIR output (Issue #562).

Extracts three small vocabularies previously threaded through the simulator
and FHIR emit paths as bare string literals:

- :class:`AdmitSource` — HL7 v2 admit-source codes (spec:
  ``http://terminology.hl7.org/CodeSystem/admit-source``).
- :class:`DischargeDisposition` — HL7 v2 discharge-disposition codes (spec:
  ``http://terminology.hl7.org/CodeSystem/discharge-disposition``).
- :class:`ActPriority` — HL7 v3 ActPriority codes (spec:
  ``http://terminology.hl7.org/CodeSystem/v3-ActPriority``).

Members cover only the values clinosim currently emits; add a member (with a
docstring citing the spec entry) when a new value is needed. ``StrEnum``
inherits from :class:`str`, so ``encounter.admit_source = AdmitSource.EMD``
stays wire-compatible with the pre-refactor ``str`` typing and existing
``str`` comparisons (``encounter.admit_source == "emd"``) continue to work.

FHIR emit sites should read ``.value`` explicitly to keep the JSON coding a
plain string literal in the output; this matches the pattern used for other
StrEnum-backed FHIR vocabularies in the codebase.
"""

from __future__ import annotations

from enum import StrEnum

from clinosim.codes.loader import code_exists

__all__ = [
    "ActPriority",
    "AdmitSource",
    "DischargeDisposition",
]


class AdmitSource(StrEnum):
    """HL7 v2 admit-source ``http://terminology.hl7.org/CodeSystem/admit-source``."""

    EMD = "emd"
    """Emergency department — inpatient admitted via ED (most common inpatient path)."""

    OUTP = "outp"
    """Outpatient department — walk-in / scheduled outpatient encounter origin."""

    BORN = "born"
    """Born in hospital — newborn admission source for a baby delivered in
    the same facility. Issue #957 perinatal chain: emitted on the newborn's
    IMP Encounter, paired with ``Encounter.partOf`` pointing at the
    mother's delivery encounter for FHIR mother→baby linkage."""


class DischargeDisposition(StrEnum):
    """HL7 v2 discharge-disposition ``http://terminology.hl7.org/CodeSystem/discharge-disposition``."""

    HOME = "home"
    """Discharged to home / self-care (default for successful inpatient completion)."""

    EXP = "exp"
    """Expired — patient died during the encounter (#299:HL7 authoritative)."""

    SNF = "snf"
    """Skilled nursing facility — survivor not safe for home at the maximum stay
    (persistent hypoxemia, impaired consciousness or hypoperfusion; Issue #2084)."""

    PSY = "psy"
    """Psychiatric hospital — ED psychiatric crisis transferred out because the
    hospital has no inpatient psychiatric unit (Issue #2124)."""

    OTHER_HCF = "other-hcf"
    """Other healthcare facility — ED febrile neonate transferred to a pediatric
    facility because the hospital has no pediatric inpatient ward (Issue #3063)."""


class ActPriority(StrEnum):
    """HL7 v3 ActPriority ``http://terminology.hl7.org/CodeSystem/v3-ActPriority``."""

    EM = "EM"
    """Emergency — highest urgency (ED encounters + inpatient admits for emergency-priority diseases)."""

    UR = "UR"
    """Urgent — inpatient admits for non-emergency-priority diseases."""

    R = "R"
    """Routine — outpatient encounters."""

    EL = "EL"
    """Elective — scheduled inpatient admissions (e.g. joint replacement)."""


# The registry files are the code lists; these enums only name their members
# for typing. Every member must be registered (spec §9, Issue #2464).
_REGISTRIES: dict[type[StrEnum], str] = {
    AdmitSource: "hl7-admit-source",
    DischargeDisposition: "hl7-discharge-disposition",
    ActPriority: "hl7-v3-actpriority",
}


def _check_registered() -> None:
    for enum, system_key in _REGISTRIES.items():
        missing = [m.value for m in enum if not code_exists(system_key, m.value, exact=True)]
        if missing:
            raise ValueError(f"{enum.__name__}: {missing} not registered in codes/data/{system_key}.yaml")


_check_registered()
