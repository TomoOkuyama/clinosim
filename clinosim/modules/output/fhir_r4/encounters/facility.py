"""FHIR R4 facility master bundle builder (Organization + Location) (FA-1 facility).

Extracted verbatim from ``fhir_r4_adapter``. Self-contained: imports only
leaf data, shared helpers, and stdlib/first-party deps — never the adapter.
"""

from __future__ import annotations

import copy
from typing import Any

from clinosim.codes import get_system_uri, tho
from clinosim.countries import lang_for
from clinosim.country_profile import country_profile
from clinosim.locale.i18n import t
from clinosim.locale.loader import load_facility_identity, vocab_display
from clinosim.modules.output.fhir_r4.lib.common import dual_slot_concept, entry, text_if_localized
from clinosim.modules.output.fhir_r4.lib.ecs_extensions import hospital_institution_code
from clinosim.modules.output.fhir_r4.lib.ids import structural_key_system, wrap_as_identifier
from clinosim.modules.output.fhir_r4.lib.jp_profiles import (
    JP_INSURANCE_MEDICAL_INSTITUTION_NO_SYSTEM,
    JP_ORGANIZATION_ECS_PROFILE,
)
from clinosim.modules.output.fhir_r4.lib.localization import _dept_display
from clinosim.modules.output.fhir_r4.lib.profile_meta import declared_profiles, profile_meta
from clinosim.modules.output.fhir_r4.lib.us_core_terminology import us_core_coding
from clinosim.modules.output.fhir_r4.medications.dispense import pharmacy_contacts, pharmacy_organizations
from clinosim.modules.staff.engine import roster_departments

LOCATION_KEY_SYSTEM = structural_key_system("location-key")


def _operating_room_type(country: str) -> dict[str, Any]:
    """Location.type of an operating room: the HSLOC coding where US Core applies
    (``us-core-location`` requires a coding), the room's name as ``text``."""
    lang = lang_for(country)
    concept: dict[str, Any] = {"text": vocab_display("care_location", "operating_room", lang)}
    coding = us_core_coding("location_type", "operating_room", country, lang)
    if coding:
        concept = {"coding": [coding], **concept}
    return concept


_ROLE_CODE_DISPLAYS = tho.displays("v3-RoleCode")
# every v3-RoleCode code the ward Locations carry as Location.type (a guard test requires each in HL7's file)
_LOCATION_TYPE_CODES = ("ER", "OF", "ICU", "RHU", "HU")


def _physical_type(code: str, phrase: str, country: str) -> dict[str, Any]:
    """``Location.physicalType``: the HL7 coding with its English display and
    the localized label in ``text`` when it differs (Issue #3026)."""
    display_en = tho.display("location-physical-type", code)
    concept: dict[str, Any] = {
        "coding": [{"system": get_system_uri("hl7-location-physical-type"), "code": code, "display": display_en}]
    }
    concept.update(text_if_localized(display_en, t(f"fhir_emit_text.{phrase}", lang_for(country))))
    return concept


def _us_facility_identity(country: str) -> dict[str, Any] | None:
    """The hospital's US identity (NPI, phone, address) when ``country`` applies US
    Core and its locale data defines one, else ``None`` (Japanese output has none)."""
    if not country_profile(country).uses("us_core"):
        return None
    return load_facility_identity(country) or None


def _us_address(identity: dict[str, Any], country: str) -> dict[str, Any]:
    """FHIR Address of the hospital from its locale identity data."""
    return {
        "use": "work",
        "line": [str(identity["address_line"])],
        "city": str(identity["city"]),
        "state": str(identity["state"]),
        "postalCode": str(identity["postal_code"]),
        "country": country,
    }


def _add_us_location_identity(loc: dict[str, Any], country: str, *, address: bool = True) -> dict[str, Any]:
    """Add the US Core Location identity to ``loc``: the business identifier (the
    hospital's NPI on the building Location, the Location id as a local key on
    every Location) and, for a Location with a street address, its phone and
    address (the hospital's; a bed has none of its own). No-op outside US output."""
    identity = _us_facility_identity(country)
    if identity is None:
        return loc
    identifiers = [wrap_as_identifier(str(loc["id"]), LOCATION_KEY_SYSTEM)]
    if loc["id"] == "loc-hospital-main":
        identifiers.insert(0, {"system": get_system_uri("us-npi"), "value": str(identity["npi"])})
    loc["identifier"] = identifiers
    if address:
        loc["telecom"] = [{"system": "phone", "value": str(identity["phone"]), "use": "work"}]
        loc["address"] = _us_address(identity, country)
    return loc


def _build_facility_bundle(hospital_config: dict, country: str) -> dict:
    """Build a FHIR Bundle containing Organization + Location for the hospital."""
    entries: list[dict] = []
    # Departments with roster staff (adds anesthesiology for operating hospitals)
    available = roster_departments(hospital_config)
    wards_map = hospital_config.get("wards", {}) or {}
    beds = hospital_config.get("resource_capacity", {}).get("inpatient_beds", 0)

    # Root hospital Organization
    #
    # C3-17: emits JP Core `JP_Organization` on JP output (adapter's post-hook
    # doesn't touch the separate facility bundle).
    #
    # Issue #746: previously emitted a SECOND Organization with id
    # `hospital-main-ecs` for JP output, carrying the `JP_Organization_eCS`
    # profile + its 6 required fields, purely so that JP-CLINS eReferral /
    # eDischargeSummary slice discriminators (type: profile, path: resolve())
    # would find an eCS-conformant target. The result was two Organization
    # resources for the same 総合病院 (id + id-ecs), which the eval axis
    # flagged as 1/17 (5.9%) eCS declaration coverage — an inconsistency
    # artefact of the two-Organization workaround.
    #
    # Merged approach: JP output emits ONE `hospital-main` Organization
    # declaring both `JP_Organization` AND `JP_Organization_eCS` profiles,
    # with the eCS-required fields populated inline. `Organization.partOf`
    # is spec-optional (min=0 in the base + `min=-` in the eCS differential,
    # which does not raise it), so a root hospital omits it — self-partOf
    # would be invalid. The 6 references from `documents/composition.py`
    # that previously pointed to `hospital-main-ecs` now resolve to the
    # same unified `hospital-main` resource.
    #
    # eCS-required fields sourced from
    # `StructureDefinition-JP-Organization-eCS.json` (min=1 or MS):
    #   - meta.profile / meta.lastUpdated
    #   - identifier:medicalInstitutionCode (system fixedUri +
    #     the hospital's 10-digit 医療機関コード, Issue #3129)
    #   - type.coding.system + code (unchanged — same "prov" already used)
    #   - name / telecom.value / address.text
    # telecom.use / address.use required binding: "home" is forbidden by
    # the spec; "work" is used.
    hosp_name = t("fhir_emit_text.community_hospital", lang_for(country))
    root_org: dict = {
        "resourceType": "Organization",
        "id": "hospital-main",
        "active": True,
        "type": [dual_slot_concept("hl7-organization-type", "prov", lang_for(country))],
        "name": hosp_name,
        "alias": [f"{beds}-bed hospital"] if beds else [],
    }
    profile = country_profile(country)
    # Issue #3203: the hospital is a JP-CLINS eCS institution where the
    # country applies JP-CLINS.
    if profile.uses("jp_clins"):
        # Static lastUpdated for determinism — hospital_config has no
        # last_updated field yet. Swap for a config-derived value when
        # institutional metadata lands.
        root_org["meta"] = {
            "profile": [
                *declared_profiles("Organization", country, "jp_core"),
                JP_ORGANIZATION_ECS_PROFILE,
            ],
            "lastUpdated": f"2026-01-01T00:00:00{profile.timezone}",
        }
        root_org["identifier"] = [
            {
                "use": "official",
                # spec fixedUri: identifier:medicalInstitutionCode.system on
                # JP_Organization_eCS; the value is the hospital's 10-digit
                # 医療機関コード (facility_identity.yaml, Issue #3129), the
                # same as the JP_eCS_InstitutionNumber extension.
                "system": JP_INSURANCE_MEDICAL_INSTITUTION_NO_SYSTEM,
                "value": hospital_institution_code(country),
            }
        ]
        root_org["telecom"] = [
            {"system": "phone", "value": str(load_facility_identity(country).get("phone") or ""), "use": "work"}
        ]
        root_org["address"] = [{"use": "work", "text": t("fhir_emit_text.hospital_address", "ja")}]
        # Issue #3155: JP_Organization_eCheckupGeneral (the health-checkup
        # report's author and custodian) requires address.postalCode.
        postal_code = str(load_facility_identity(country).get("postal_code") or "")
        if postal_code:
            root_org["address"][0]["postalCode"] = postal_code
    us_identity = _us_facility_identity(country)
    if us_identity is not None:
        # US Core Organization: the hospital's NPI, phone and address (locale data).
        root_org["identifier"] = [
            {"use": "official", "system": get_system_uri("us-npi"), "value": str(us_identity["npi"])}
        ]
        root_org["telecom"] = [{"system": "phone", "value": str(us_identity["phone"]), "use": "work"}]
        root_org["address"] = [_us_address(us_identity, country)]
    entries.append(entry(root_org))

    # Issue #4833: the community pharmacies that fill the take-home prescriptions of a
    # US export (the performer of a MedicationDispense); a country that does not apply
    # US Core has no dispenses and so no pharmacy records.
    if profile.uses("us_core"):
        contacts = pharmacy_contacts()
        for pharmacy_id, pharmacy_name in pharmacy_organizations():
            contact = contacts[pharmacy_id]
            entries.append(
                entry(
                    {
                        "resourceType": "Organization",
                        "id": pharmacy_id,
                        "active": True,
                        "type": [dual_slot_concept("hl7-organization-type", "prov", lang_for(country))],
                        "name": pharmacy_name,
                        # Issue #5348: the invented phone and address of the settings file.
                        "telecom": [{"system": "phone", "value": contact["phone"], "use": "work"}],
                        "address": [_us_address(contact, country)],
                    }
                )
            )

    # Main-building Location — referenced by PractitionerRole.location fallback
    # (CY8-07) for staff without a ward assignment. fix 2: the
    # reference existed since but the resource was never emitted
    # (dangling reference, eval reference_integrity FAIL).
    main_loc = {
        "resourceType": "Location",
        "id": "loc-hospital-main",
        **profile_meta("Location", country, "jp_core", "us_core"),
        "status": "active",
        "name": hosp_name,
        "type": [
            {
                "coding": [
                    {
                        "system": get_system_uri("hl7-v3-rolecode"),
                        "code": "HOSP",
                        "display": tho.display("v3-RoleCode", "HOSP"),
                    }
                ],
            }
        ],
        "physicalType": _physical_type("bu", "location_type_building", country),
        "managingOrganization": {"reference": "Organization/hospital-main"},
    }
    entries.append(entry(_add_us_location_identity(main_loc, country)))

    # Facility-shared generic infusion pump Device — referenced by
    # MedicationAdministration.device for continuous IV infusions (CY8-20).
    # fix 2: same dangling-reference closure as loc-hospital-main.
    # Real EHRs reference a shared pump asset rather than issuing one per
    # patient, so a single facility-level Device is clinically appropriate.
    pump_device = {
        "resourceType": "Device",
        "id": "dev-infusion-pump",
        "status": "active",
        "type": {
            "coding": [
                {
                    "system": get_system_uri("snomed-ct"),
                    "code": "433296005",
                    # Issue #3026: English SNOMED display; the label is text.
                    "display": t("fhir_emit_text.infusion_pump_snomed", "en"),
                }
            ],
            "text": t("fhir_emit_text.generic_infusion_pump", lang_for(country)),
        },
        "owner": {"reference": "Organization/hospital-main"},
    }
    entries.append(entry(pump_device))

    # Department Organizations (one per available_department)
    # Department orgs use base JP_Organization only (JP output) — they are
    # not JP-CLINS eCS institutions, only intra-hospital sub-organizations.
    _dept_jp_profile = profile_meta("Organization", country)
    for dept in available:
        display = _dept_display(dept, country)
        dept_org = {
            "resourceType": "Organization",
            "id": f"dept-{dept.replace('_', '-')}",
            **_dept_jp_profile,
            "active": True,
            "type": [dual_slot_concept("hl7-organization-type", "dept", lang_for(country))],
            "name": display,
            "partOf": {"reference": "Organization/hospital-main"},
        }
        # Issue #5348: a department is reached at the hospital's telephone number and address.
        # Payers and the public newborn-screening laboratory stand for real bodies, so no
        # invented address is put on them.
        for field in ("telecom", "address"):
            if root_org.get(field):
                dept_org[field] = copy.deepcopy(root_org[field])
        entries.append(entry(dept_org))
        # CO-5: also emit a Location per department so
        # AMB / EMER Encounter.location = Location/loc-dept-{dept} resolves.
        # Previously only ward + bed Locations existed; AMB visits linked
        # to nothing physical.
        _dept_type = "OUTPHARM" if dept == "pharmacy" else "OF"
        dept_loc = {
            "resourceType": "Location",
            "id": f"loc-dept-{dept.replace('_', '-')}",
            # chain #2: JP Core Location profile.
            **profile_meta("Location", country, "jp_core", "us_core"),
            "status": "active",
            "name": display,
            # C4-14: Location.type per FHIR spec
            # (HL7 v3-RoleCode _ServiceDeliveryLocationRoleType). Departments
            # are outpatient service delivery locations.
            "type": [
                {
                    "coding": [
                        {
                            "system": get_system_uri("hl7-v3-rolecode"),
                            "code": _dept_type,
                            "display": tho.display("v3-RoleCode", _dept_type),
                        }
                    ],
                }
            ],
            "physicalType": _physical_type("area", "location_type_area", country),
            # Issue #2624: every area, ward and room sits in the hospital building.
            "partOf": {"reference": "Location/loc-hospital-main"},
            "managingOrganization": {"reference": f"Organization/dept-{dept.replace('_', '-')}"},
        }
        entries.append(entry(_add_us_location_identity(dept_loc, country)))

    # Ward Location resources + Bed Locations (partOf ward)
    ward_capacity = hospital_config.get("ward_capacity", {}) or {}
    seen_wards: set[str] = set()
    for dept, ward_list in wards_map.items():
        for ward in ward_list:
            if ward in seen_wards:
                continue
            seen_wards.add(ward)
            phys_type = "wa"  # Ward
            if ward == "ER":
                phys_type = "area"
                # #299: the code "area" of location-physical-type; the ER semantic is kept in Location.name.
            elif ward == "OPD":
                phys_type = "area"  # #299: the same code
            org_ref = f"Organization/dept-{dept.replace('_', '-')}"
            # C4-14: Location.type per HL7 v3-RoleCode.
            if ward == "ER":
                _type_code = "ER"
            elif ward == "OPD":
                # feedback FB-F7: OUTPT は v3-RoleCode 未定義、OF (Outpatient Facility) 使用
                _type_code = "OF"
            elif ward.startswith("ICU") or ward == "ICU":
                _type_code = "ICU"
            elif "REHAB" in ward.upper() or "回復期" in ward:
                # RHU "Rehabilitation hospital unit": HL7's own code for this ward (v3-RoleCode, a sibling of ICU/ER
                # under HU), in the US Core location-type value set through v3-ServiceDeliveryLocationRoleType
                _type_code = "RHU"
            else:
                _type_code = "HU"
            _type_display = _ROLE_CODE_DISPLAYS[_type_code]["en"]
            ward_loc = {
                "resourceType": "Location",
                "id": f"loc-ward-{ward}",
                # chain #2: JP Core Location profile.
                **profile_meta("Location", country, "jp_core", "us_core"),
                "status": "active",
                "name": t("fhir_emit_text.ward", lang_for(country), n=ward)
                if ward not in ("ER", "OPD")
                else vocab_display("care_location", ward, lang_for(country)),
                "type": [
                    {
                        "coding": [
                            {
                                "system": get_system_uri("hl7-v3-rolecode"),
                                "code": _type_code,
                                "display": _type_display,
                            }
                        ],
                    }
                ],
                "physicalType": {
                    "coding": [
                        {
                            "system": get_system_uri("hl7-location-physical-type"),
                            "code": phys_type,
                            "display": tho.display("location-physical-type", phys_type),
                        }
                    ],
                },
                "partOf": {"reference": "Location/loc-hospital-main"},
                "managingOrganization": {"reference": org_ref},
            }
            entries.append(entry(_add_us_location_identity(ward_loc, country)))

            # Bed Location resources for inpatient wards
            if ward not in ("ER", "OPD"):
                bed_count = ward_capacity.get(ward, 0)
                for bed_idx in range(1, bed_count + 1):
                    bed_id = f"{ward}-{bed_idx:02d}"
                    bed_loc = {
                        "resourceType": "Location",
                        "id": f"loc-bed-{bed_id}",
                        # chain #2: JP Core Location profile.
                        **profile_meta("Location", country, "jp_core", "us_core"),
                        "status": "active",
                        "name": t("fhir_emit_text.bed", lang_for(country), n=bed_id),
                        # C4-14: Location.type per HL7 v3-RoleCode.
                        "type": [
                            {
                                "coding": [
                                    {
                                        "system": get_system_uri("hl7-v3-rolecode"),
                                        "code": "HU",
                                        "display": tho.display("v3-RoleCode", "HU"),
                                    }
                                ],
                            }
                        ],
                        "physicalType": {
                            "coding": [
                                {
                                    "system": get_system_uri("hl7-location-physical-type"),
                                    "code": "bd",
                                    "display": tho.display("location-physical-type", "bd"),
                                }
                            ],
                        },
                        "partOf": {"reference": f"Location/loc-ward-{ward}"},
                        "managingOrganization": {"reference": org_ref},
                    }
                    entries.append(entry(_add_us_location_identity(bed_loc, country, address=False)))

    # Operating room Location resources
    n_or = int((hospital_config.get("resource_capacity") or {}).get("operating_rooms", 0))
    if n_or > 0:
        # Associate OR with general_surgery department if available, else root
        or_org_ref = (
            "Organization/dept-general-surgery" if "general_surgery" in available else "Organization/hospital-main"
        )
        for i in range(1, n_or + 1):
            or_loc = {
                "resourceType": "Location",
                "id": f"loc-or-{i}",
                # chain #2: JP Core Location profile.
                **profile_meta("Location", country, "jp_core", "us_core"),
                "status": "active",
                "name": t("fhir_emit_text.operating_room", lang_for(country), n=i),
                "physicalType": {
                    "coding": [
                        {
                            "system": get_system_uri("hl7-location-physical-type"),
                            "code": "ro",
                            "display": tho.display("location-physical-type", "ro"),
                        }
                    ],
                },
                # v3-RoleCode has no operating-room code (#327: two unknown-code
                # errors; the near code SU is a clinic, not a room). US output
                # codes the type in the CDC HSLOC system that us-core-location's
                # value set lists (Issue #4835); Japanese output stays text-only
                # (FHIR R4 Location.type is a preferred binding there).
                "type": [_operating_room_type(country)],
                "partOf": {"reference": "Location/loc-hospital-main"},
                "managingOrganization": {"reference": or_org_ref},
            }
            entries.append(entry(_add_us_location_identity(or_loc, country)))

    return {
        "resourceType": "Bundle",
        "id": "facility",
        "type": "collection",
        "entry": entries,
    }
