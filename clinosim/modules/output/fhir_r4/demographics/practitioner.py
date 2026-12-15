"""FHIR R4 Practitioner / PractitionerRole resource builders (FA-1 Phase 4).

Extracted verbatim from ``fhir_r4_adapter``. Both builders are self-contained:
they depend only on :mod:`clinosim.codes` and the leaf reference/localization
modules, so they import no helpers back through the adapter facade.
"""

from __future__ import annotations

import hashlib
from typing import Any

from clinosim.codes import display as registry_display
from clinosim.codes import get_system_uri, tho
from clinosim.countries import lang_for
from clinosim.country_profile import country_profile
from clinosim.locale.loader import (
    department_display,
    department_specialty_snomed,
    load_clinician_roles,
    load_practitioner_qualifications,
    role_display,
)
from clinosim.locale.localized import localized
from clinosim.locale.snomed_policy import snomed_text
from clinosim.modules.output.fhir_r4.demographics.patient import _given_part
from clinosim.modules.output.fhir_r4.lib.common import (
    display_entry,
    dual_slot_concept,
    system_coding,
    text_if_localized,
)
from clinosim.modules.output.fhir_r4.lib.profile_meta import profile_meta
from clinosim.modules.output.fhir_r4.lib.us_core_terminology import us_core_coding

# Issue #1986: US Core 6.1.0 Practitioner profile marks the NPI
# identifier slice as must-support. System URI is the HL7-registered
# NPI OID alias; see http://hl7.org/fhir/sid/us-npi.
_US_NPI_SYSTEM = get_system_uri("us-npi")
_US_NPI_SALT = "practitioner-npi"
# NPPES-canonical NPI prefix (ISO Issuer Identifier for US healthcare
# providers) — used as the Luhn checksum anchor; the published NPI
# is the trailing 10 digits only.
_NPI_LUHN_PREFIX = "80840"


def _npi_luhn_check_digit(base9: str) -> str:
    """Compute the NPI Luhn check digit over ``80840 + base9`` (CMS NPPES).

    The published NPI is ``base9 + check_digit`` — a 10-digit numeric
    string that validates with the Luhn mod-10 algorithm when prefixed
    by ``80840`` (ISO Issuer Identifier for US healthcare providers).
    """
    assert len(base9) == 9 and base9.isdigit()
    total = 0
    # Doubled positions (counting from the right, starting with the
    # position immediately left of the check digit) alternate from the
    # last digit of base9 backward through the 80840 prefix.
    anchored = _NPI_LUHN_PREFIX + base9
    for i, ch in enumerate(reversed(anchored)):
        n = int(ch)
        # i=0 is the digit immediately left of the (yet-to-be-set)
        # check digit — doubled per standard Luhn.
        if i % 2 == 0:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return str((10 - (total % 10)) % 10)


def _build_us_npi(staff_id: str) -> str:
    """Deterministic synthetic NPI for a US-cohort Practitioner (Issue #1986).

    Derives a 9-digit base from ``sha256(salt + staff_id)`` and appends
    the NPPES Luhn check digit. A pure function of the staff id (no random
    stream is drawn), so re-runs are byte-identical.
    """
    digest = hashlib.sha256(f"{_US_NPI_SALT}:{staff_id}".encode()).hexdigest()
    base9 = f"{int(digest[:16], 16) % 10**9:09d}"
    return base9 + _npi_luhn_check_digit(base9)


def _build_us_npi_identifier(staff_id: str) -> dict[str, Any]:
    """Build the US NPI ``identifier`` entry (Issue #1986)."""
    return {
        "use": "official",
        "type": {
            "coding": [
                {
                    "system": get_system_uri("hl7-v2-0203"),
                    "code": "NPI",
                    "display": tho.display("v2-0203", "NPI"),
                }
            ],
            "text": "NPI",
        },
        "system": _US_NPI_SYSTEM,
        "value": _build_us_npi(staff_id),
    }


def _license_number(staff_id: str, salt: str, digits: int) -> str:
    """Derive a deterministic zero-padded license number for a staff_id.

    Issue #962: JP MHLW 免許登録番号 (医籍番号 / 看護師籍登録番号 /
    薬剤師名簿登録番号 …) is a per-practitioner identifier issued at
    license grant. clinosim does not simulate license issuance, so we
    derive a stable synthetic value from ``sha256(salt + staff_id)`` —
    a pure function of the staff id that draws from no random
    stream.
    """
    digest = hashlib.sha256(f"{salt}:{staff_id}".encode()).hexdigest()
    modulus = 10**digits
    value = int(digest[:16], 16) % modulus
    return f"{value:0{digits}d}"


def _build_jp_qualifications(staff: dict, staff_id: str, country: str) -> list[dict[str, Any]]:
    """Build JP MHLW-coded ``Practitioner.qualification`` entries (Issue #962).

    Returns:
        Empty list when the JP qualification yaml is unavailable or the
        role is unmapped — callers then fall through to the pre-#962
        v2-0360 / text-only qualification code path so we never regress
        existing coverage.

        Otherwise a 1- or 2-element list:

        * ``[0]`` — MHLW national license (医師 / 看護師 / 薬剤師 …).
        * ``[1]`` — physician specialty board (循環器専門医 / …) when the
          role is physician/radiologist AND the staff's specialty (or
          department) maps to a board in
          ``physician_specialty_boards``.
    """
    cfg = load_practitioner_qualifications(country)
    if not cfg:
        return []
    role = staff.get("role", "")
    qual_codes = cfg.get("qualification_codes", {}) or {}
    entry = qual_codes.get(role)
    if not entry:
        return []
    system = cfg.get("code_system", "")
    qual_year = staff.get("qualification_year")

    def _qualification(code: str, display: str) -> dict[str, Any]:
        q: dict[str, Any] = {
            "code": {
                "coding": [{"system": system, "code": code, "display": display}],
                "text": display,
            }
        }
        if qual_year:
            q["period"] = {"start": f"{qual_year}-01-01"}
        return q

    qualifications: list[dict[str, Any]] = [_qualification(entry["code"], entry["display"])]

    # Physician / radiologist specialty board (専門医資格) as qualification[1].
    if role in ("physician", "radiologist"):
        specialty = staff.get("specialty", "") or staff.get("department", "")
        boards = cfg.get("physician_specialty_boards", {}) or {}
        board = boards.get(specialty) or boards.get(staff.get("department", ""))
        if board:
            qualifications.append(_qualification(board["code"], board["display"]))
    return qualifications


def _build_jp_license_identifier(staff: dict, staff_id: str, country: str) -> dict[str, Any] | None:
    """Build the JP MHLW regulatory-license ``identifier`` entry (Issue #962).

    Returns ``None`` when the yaml is unavailable, the role is unmapped
    (e.g. MSW — not an MHLW-licensed profession in JP), or the config
    is malformed. The value is the human-readable form
    ``{prefix}{zero-padded digits}{suffix}`` (e.g. "第012345号") so a
    reader displaying `.value` directly sees the conventional 医籍番号
    rendering.
    """
    cfg = load_practitioner_qualifications(country)
    if not cfg:
        return None
    role = staff.get("role", "")
    lic_map = cfg.get("license_identifiers", {}) or {}
    lic = lic_map.get(role)
    if not lic:
        return None
    salt = cfg.get("license_identifier_salt", "practitioner-license")
    digits = int(lic.get("digits", 6))
    number = _license_number(staff_id, salt, digits)
    formatted = f"{lic.get('prefix', '')}{number}{lic.get('suffix', '')}"
    label = lic.get("label", "medical-license")
    return {
        "use": "official",
        "type": {"text": label},
        "system": lic["system"],
        "value": formatted,
    }


def _work_telecom(staff: dict) -> list[dict[str, str]]:
    """The staff member's work phone and e-mail as FHIR ContactPoints.

    Shared by Practitioner and PractitionerRole (constraint pd-1: a role has
    contact information or an endpoint; Issue #4826).
    """
    telecoms: list[dict[str, str]] = []
    if staff.get("phone"):
        telecoms.append({"system": "phone", "value": staff["phone"], "use": "work"})
    if staff.get("email"):
        telecoms.append({"system": "email", "value": staff["email"], "use": "work"})
    return telecoms


def _build_practitioner(staff_id: str, roster_map: dict[str, dict] | None, country: str) -> dict:
    """Build FHIR Practitioner resource. Uses roster data when available.

    Issue #3145: the JP Core / US Core elements follow the FHIR profiles the
    country profile applies (``profile.uses``)."""
    profile = country_profile(country)
    resource: dict[str, Any] = {
        "resourceType": "Practitioner",
        "id": staff_id,
        # chain #2: JP Core Practitioner profile.
        **profile_meta("Practitioner", country),
        "active": True,
        "identifier": [{"system": "urn:clinosim:staff", "value": staff_id}],
    }

    staff = (roster_map or {}).get(staff_id)
    # Issue #962: JP MHLW 免許登録番号 (医籍番号 / 看護師籍登録番号 /
    # 薬剤師名簿登録番号 …) as a second identifier entry alongside the
    # internal staff key. Deterministic per-staff_id (SHA-256 salted),
    # a pure function of the id (no random stream). US path unchanged.
    if staff and profile.uses("jp_core"):
        lic_ident = _build_jp_license_identifier(staff, staff_id, country)
        if lic_ident:
            resource["identifier"].append(lic_ident)
    # Issue #1986: US Core requires an NPI identifier on every
    # Practitioner. Deterministic per-staff_id (SHA-256 salted + Luhn
    # check digit; no random stream). Emitted independently of the roster
    # entry so every US Practitioner reference resolves to an NPI.
    if profile.uses("us_core"):
        resource["identifier"].append(_build_us_npi_identifier(staff_id))
    if staff:
        full_name = staff.get("name", "")
        role = staff.get("role", "")

        # Parse name (JP: "姓 名", US: "given family")
        parts = full_name.split(" ", 1)
        if len(parts) == 2:
            # Determine ordering by checking for non-ASCII
            if any(ord(c) > 0x3000 for c in full_name):
                family, given = parts[0], parts[1]
            else:
                given, family = parts[0], parts[1]
        else:
            family, given = full_name, ""

        name_obj: dict[str, Any] = {"family": family, **_given_part(given)}
        # Issue #3141: the title is country data (country profile
        # ``formats.physician_name_prefix``; none in JP).
        _prefix = profile.formats.physician_name_prefix
        if role in ("physician", "radiologist") and _prefix:
            name_obj["prefix"] = [_prefix]
        # C3-01: JP Core requires kanji (IDE)
        # representation tag on Practitioner names as well as Patient.
        # C2-19 continuation: Kana SYL entry now
        # emitted when roster generation populated `name_phonetic`.
        # names.yaml carries kana column for every kanji entry so JP
        # rosters always fill this field.
        names_list: list[dict[str, Any]] = []
        if profile.uses("jp_core"):
            names_list.append(
                {
                    **name_obj,
                    "use": "official",
                    "extension": [
                        {
                            "url": "http://hl7.org/fhir/StructureDefinition/iso21090-EN-representation",
                            "valueCode": "IDE",
                        }
                    ],
                }
            )
            phonetic = staff.get("name_phonetic", "")
            if phonetic:
                p_parts = phonetic.split(" ", 1)
                if len(p_parts) == 2:
                    p_family, p_given = p_parts[0], p_parts[1]
                else:
                    p_family, p_given = phonetic, ""
                names_list.append(
                    {
                        "use": "official",
                        "family": p_family,
                        **_given_part(p_given),
                        "extension": [
                            {
                                "url": "http://hl7.org/fhir/StructureDefinition/iso21090-EN-representation",
                                "valueCode": "SYL",
                            }
                        ],
                    }
                )
        else:
            names_list.append(name_obj)
        resource["name"] = names_list

        # Gender
        sex = staff.get("sex", "")
        if sex == "M":
            resource["gender"] = "male"
        elif sex == "F":
            resource["gender"] = "female"

        # Telecom
        telecoms = _work_telecom(staff)
        if telecoms:
            resource["telecom"] = telecoms

        # Qualification
        # feedback FB-F7: HL7 v2-0360 CodeSystem に含まれない code(RD 等)は
        # validator に "code 未定義" と reject される。v2-0360 に含まれる code
        # (MD/DO/RN/PA 等)は system 付き coding、それ以外は text-only fallback。
        # v2-0360 定義済 code(HL7 official table 0360)
        # #299:PT/OT/MSW/ST は v2-0360 に存在しない code(HAPI
        # は tx-server-build/CodeSystem-v2-0360.json 権威 61 concepts のみ受理)。
        # 従来 fabricated として登録していたため v5 で 10 件 unknown-code error。
        # v2-0360 未定義 code(PT/OT/ST/MSW/RD 等)は text-only fallback へ。
        _V2_0360_VALID_CODES = {
            "MD",
            "DO",
            "RN",
            "LPN",
            "PA",
            "NP",
            "CNM",  # 医師系 + 看護系
            "BA",
            "BS",
            "MBA",
            "MS",
            "MA",
            "PHD",  # 学位系
        }
        # Issue #962: JP-CLINS MHLW-coded qualification (with physician
        # specialty board as qualification[1]). When the JP yaml is
        # available AND covers this role, the coded emit replaces the
        # v0.5.0 text-only fallback for allied-health roles (PH/PT/OT/ST/
        # RD/MSW/TECH) and lifts physicians from bare `MD` to `MD +
        # 循環器専門医`. Falls through to the pre-#962 v2-0360 / text-only
        # path when the yaml is absent or the role is unmapped so we
        # never regress existing qualification coverage.
        jp_quals = _build_jp_qualifications(staff, staff_id, country) if profile.uses("jp_core") else []
        if jp_quals:
            resource["qualification"] = jp_quals
            qual = None
        else:
            qual = _role_qualification(role)
        if qual:
            _qual_code, _qual_label_map = qual
            _qual_label = localized(_qual_label_map, lang_for(country))
            if _qual_code in _V2_0360_VALID_CODES:
                # Issue #3180: HL7 v2-0360 is English-only (code-mapping spec
                # §5.3): the coding keeps the English display, the label in
                # the output language goes in text.
                # HL7's display; a code its file does not list (LPN) keeps clinosim's own English label (a follow-up)
                _published = tho.displays("v2-0360").get(_qual_code)
                _qual_display_en = _published["en"] if _published else localized(_qual_label_map, "en")
                qualification: dict[str, Any] = {
                    "code": {
                        "coding": [
                            {
                                "system": get_system_uri("hl7-v2-0360"),
                                "code": _qual_code,
                                "display": _qual_display_en,
                            }
                        ],
                        **text_if_localized(_qual_display_en, _qual_label),
                    },
                }
            else:
                # v2-0360 未定義 code(RD 管理栄養士 等)は text-only
                qualification = {"code": {"text": _qual_label}}
            qual_year = staff.get("qualification_year")
            if qual_year:
                qualification["period"] = {"start": f"{qual_year}-01-01"}
            resource["qualification"] = [qualification]

    return resource


def _role_qualification(role: str) -> tuple[str, dict[str, str]] | None:
    """``(code, display language map)`` of a staff role's qualification from
    the role table (Issue #2270); ``None`` when the role has no qualification."""
    qual = (load_clinician_roles().get(role) or {}).get("qualification")
    if not isinstance(qual, dict) or not qual.get("code"):
        return None
    return str(qual["code"]), dict(qual.get("display") or {})


def _build_practitioner_role(
    staff_id: str,
    roster_map: dict[str, dict] | None,
    country: str,
) -> dict | None:
    """Build FHIR PractitionerRole resource (specialty + department)."""
    staff = (roster_map or {}).get(staff_id)
    if not staff:
        return None

    role = staff.get("role", "")
    department = staff.get("department", "")
    specialty = staff.get("specialty", "") or department

    # Issue #2270: the HL7 practitioner-role code, the display title and the
    # specialty come from the role and department tables
    # (codes/data/clinosim-clinician-role.yaml, department_display.yaml).
    lang = lang_for(country)
    _role_entry = load_clinician_roles().get(role) or {}
    role_code = str(_role_entry.get("practitioner_role") or "")
    # Issue #2625: an occupation the HL7 practitioner-role CodeSystem lacks is
    # coded in SNOMED CT; text-only only for a role with neither.
    occupation_snomed = "" if role_code else str(_role_entry.get("occupation_snomed") or "")
    _text_only_display = role_display(role, lang) if role and not role_code and not occupation_snomed else ""
    _snomed_code = department_specialty_snomed(specialty)

    resource: dict[str, Any] = {
        "resourceType": "PractitionerRole",
        "id": f"role-{staff_id}",
        # chain #2: JP Core PractitionerRole profile.
        **profile_meta("PractitionerRole", country),
        "active": True,
        "practitioner": {"reference": f"Practitioner/{staff_id}"},
    }
    # Issue #4826: pd-1 (contact information or an endpoint) - the role is held at
    # the facility, so its contact is the staff member's work phone and e-mail.
    _telecoms = _work_telecom(staff)
    if _telecoms:
        resource["telecom"] = _telecoms

    # Organization (department) reference
    # CY8-08 fix:department 未指定 or 支援部門は
    # hospital-main を fallback として emit(83.8% → 100%)。
    if department and department not in ("laboratory", "radiology", "pharmacy"):
        resource["organization"] = {
            "reference": f"Organization/dept-{department.replace('_', '-')}",
        }
    else:
        resource["organization"] = {
            "reference": "Organization/hospital-main",
        }

    # Location reference (for nurses assigned to a ward)
    # CY8-07 fix:ward 未指定 staff は hospital-main
    # Location を fallback として emit(46.8% → 100%)。
    ward = staff.get("ward", "")
    if ward:
        resource["location"] = [
            {
                "reference": f"Location/loc-ward-{ward}",
            }
        ]
    else:
        resource["location"] = [
            {
                "reference": "Location/loc-hospital-main",
            }
        ]

    # CY8-06 fix:PractitionerRole.period.start を
    # データ収集開始起点(2024-01-01)を default に emit。従来 0/111 → 100%。
    # 実運用では雇用開始日を使うが、CIF に staff の hire_date は無いため
    # simulator の period 全体を staff の active period として近似。
    resource["period"] = {
        "start": staff.get("period_start", "2024-01-01"),
    }

    if role_code:
        # C2-07: resolve display via codes/data/
        # hl7-practitioner-role.yaml — was raw code with no display.
        # Issue #4835: US output adds the SNOMED CT function US Core's Care
        # Team Member Function value set lists (none for Japanese output).
        _codings = [system_coding("hl7-practitioner-role", role_code, lang_for(country))]
        _function = us_core_coding("practitioner_role_function", role_code, country, lang_for(country))
        if _function:
            _codings.append(_function)
        resource["code"] = [{"coding": _codings}]
    elif occupation_snomed:
        resource["code"] = [dual_slot_concept("snomed-ct", occupation_snomed, lang)]
    elif _text_only_display:
        resource["code"] = [{"text": _text_only_display}]

    if _snomed_code:
        # C5-05: specialty display from snomed-ct.yaml (内科 / 循環器内科 …).
        _spec_display = snomed_text(_snomed_code, lang) or department_display(specialty, lang)
        resource["specialty"] = [
            {
                "coding": [
                    {
                        "system": get_system_uri("snomed-ct"),
                        "code": _snomed_code,
                        # Issue #3026: English SNOMED display; the label is text.
                        **display_entry(registry_display("snomed-ct", _snomed_code, "en") or ""),
                    }
                ],
                "text": _spec_display,
            }
        ]
    else:
        # CY8-05 fix:allied-health / nurse など
        # SNOMED specialty 未マッピングの staff にも text-only specialty
        # を emit(42.3% → 100%)。Issue #2625: the department (the role
        # title names the profession, not a specialty); the role title only
        # for staff with no department.
        if department:
            _spec_text = department_display(specialty, lang)
        else:
            _spec_text = role_display(role, lang) if role else ""
        if _spec_text:
            resource["specialty"] = [{"text": _spec_text}]

    return resource
