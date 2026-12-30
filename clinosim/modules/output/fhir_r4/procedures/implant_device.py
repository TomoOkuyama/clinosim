"""US Core implantable Device resources (UDI) for the implants of an operation.

An operation leaves devices in the patient (a stent, a pacemaker generator and its
leads, a knee prosthesis, a hip screw, ...); the procedure record lists them in
``implants_used``. In US output each one becomes a FHIR ``Device`` that follows
the US Core implantable-device profile: a Unique Device Identifier (UDI) carrier
(a GS1 product number and the printed label text), the manufacture and expiry
dates, the lot, the serial number where the device is serialized, the SNOMED CT
device type and the patient. The ``Procedure`` names the same Devices in
``focalDevice``.

Every value is synthetic and derived from a hash of the procedure's stable key:
no random stream is drawn, so the same cohort options give the same UDIs. The
product numbers start with GS1 prefix 989, which GS1 General Specifications
Release 18 lists as reserved for future coupon identification, so no company
prefix of that release begins with it (see the YAML header). The device list is ``reference_data/implant_devices.yaml``.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from functools import cache
from pathlib import Path
from typing import Any

from clinosim.codes import display as registry_display
from clinosim.codes import get_system_uri
from clinosim.countries import lang_for
from clinosim.country_profile import country_profile
from clinosim.datafiles import load_data_yaml
from clinosim.determinism import sha_index
from clinosim.locale.snomed_policy import snomed_text
from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
from clinosim.modules.output.fhir_r4.lib.common import display_entry
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.ids import derive_opaque_id, structural_key_system, wrap_as_identifier
from clinosim.modules.output.fhir_r4.lib.profile_meta import profile_meta
from clinosim.next_change import report
from clinosim.timeutil import parse_iso_date

__all__ = ["ImplantSpec", "gs1_check_digit", "implant_catalog", "implant_devices_of_procedure"]

_DATA = Path(__file__).resolve().parents[1] / "reference_data" / "implant_devices.yaml"
# Key of the profile variant in fhir-profiles-us-core.yaml (a builder declares it itself).
_PROFILE_VARIANT = "Device/Implantable"
IMPLANT_DEVICE_KEY_SYSTEM = structural_key_system("implant-device-key")
# Characters of a lot / serial number (GS1 AI 10 and 21 allow more; these are plain and safe).
_LABEL_CHARS = "0123456789ABCDEFGHJKLMNPQRSTUVWXYZ"


@dataclass(frozen=True)
class ImplantSpec:
    """One implantable device of ``implant_devices.yaml`` with its product number."""

    slug: str
    snomed_code: str
    manufacturer: str
    model_number: str
    model_name: str
    serialized: bool
    shelf_life_months: int
    gtin14: str


def gs1_check_digit(body: str) -> str:
    """GS1 check digit of ``body`` (the digits before it: 13 for a GTIN-14).

    Digits are weighted 3, 1, 3, 1, ... from the right (the digit next to the
    check digit has weight 3); the check digit brings the weighted sum up to a
    multiple of ten.
    """
    if not body.isdigit():
        raise ValueError(f"GS1 body must be digits, got {body!r}")
    total = sum(int(ch) * (3 if i % 2 == 0 else 1) for i, ch in enumerate(reversed(body)))
    return str((10 - total % 10) % 10)


@cache
def _load_data() -> dict[str, Any]:
    return load_data_yaml(_DATA)


@cache
def implant_catalog() -> dict[str, ImplantSpec]:
    """The implantable devices by procedure implant name (``implants_used`` entry)."""
    data = _load_data()
    gs1 = data["gs1"]
    makers = data["manufacturers"]
    out: dict[str, ImplantSpec] = {}
    for slug, row in data["implants"].items():
        maker = makers[row["manufacturer"]]
        body = f"{gs1['indicator_digit']}{gs1['synthetic_prefix']}{maker['labeler_number']}{row['model_number']}"
        out[slug] = ImplantSpec(
            slug=slug,
            snomed_code=str(row["snomed_code"]),
            manufacturer=str(maker["name"]),
            model_number=str(row["model_number"]),
            model_name=str(row["model_name"]),
            serialized=bool(row["serialized"]),
            shelf_life_months=int(row["shelf_life_months"]),
            gtin14=body + gs1_check_digit(body),
        )
    return out


def _add_months(day: date, months: int) -> date:
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def _label_text(salt: str, length: int) -> str:
    return "".join(_LABEL_CHARS[sha_index(f"{salt}:{i}", len(_LABEL_CHARS), 2)] for i in range(length))


def implant_device_key(procedure_key: str, slug: str) -> str:
    """Stable key of the Device an implant of the procedure with key ``procedure_key`` becomes."""
    return f"{procedure_key}-implant-{slug.replace(' ', '-')}"


def implant_devices_of_procedure(proc: dict, procedure_key: str, patient_id: str, country: str) -> list[dict]:
    """The US Core implantable Devices of the implants of one CIF procedure.

    Empty for a country that does not apply US Core, for a procedure without
    implants and for an implant name that has no entry in the device list.
    The manufacture date lies a hash-chosen number of days (``manufacture_lead_days``)
    before the day of the operation, the expiry date the device's shelf life
    after the manufacture date, so the implant is within its date on the day
    it was placed.
    """
    if not country_profile(country).uses("us_core"):
        return []
    implant_day = parse_iso_date(proc.get("start_datetime"))
    if implant_day is None:
        return []
    data = _load_data()
    lead = data["manufacture_lead_days"]
    lang = lang_for(country)
    out: list[dict] = []
    for slug in proc.get("implants_used") or []:
        spec = implant_catalog().get(str(slug))
        if spec is None:
            continue
        key = implant_device_key(procedure_key, spec.slug)
        made = implant_day - timedelta(days=lead["min"] + sha_index(f"{key}:lead", lead["max"] - lead["min"] + 1))
        expires = _add_months(made, spec.shelf_life_months)
        lot = "L" + _label_text(f"{spec.slug}:{made.isoformat()}:lot", 6)
        hrf = f"(01){spec.gtin14}(11){made:%y%m%d}(17){expires:%y%m%d}(10){lot}"
        device: dict[str, Any] = {
            "resourceType": "Device",
            "id": derive_opaque_id("dev-", key),
            **profile_meta(_PROFILE_VARIANT, country, "us_core"),
            "identifier": [wrap_as_identifier(key, IMPLANT_DEVICE_KEY_SYSTEM)],
            "status": "active",
            "udiCarrier": [
                {
                    "deviceIdentifier": spec.gtin14,
                    "carrierHRF": hrf,
                }
            ],
            "manufacturer": spec.manufacturer,
            "manufactureDate": made.isoformat(),
            "expirationDate": expires.isoformat(),
            "lotNumber": lot,
            "deviceName": [{"name": spec.model_name, "type": "udi-label-name"}],
            "modelNumber": spec.model_number,
            "type": {
                "coding": [
                    {
                        "system": get_system_uri("snomed-ct"),
                        "code": spec.snomed_code,
                        **display_entry(registry_display("snomed-ct", spec.snomed_code, "en") or ""),
                    }
                ],
                **({"text": text} if (text := snomed_text(spec.snomed_code, lang)) else {}),
            },
            "patient": patient_ref(patient_id),
        }
        if spec.serialized:
            serial = _label_text(f"{key}:serial", 10)
            device["serialNumber"] = serial
            device["udiCarrier"][0]["carrierHRF"] = f"{hrf}(21){serial}"
        out.append(device)
    return out


def _bb_implantable_device(ctx: BundleContext) -> list[dict]:
    """Build the implantable Devices of the record's procedures (US output)."""
    from clinosim.modules.output.fhir_r4.procedures.procedures import procedure_occurrences, procedure_structural_key

    procs = ctx.record.get("procedures", []) or []
    if not procs:
        return []
    ranks = procedure_occurrences(procs, ctx.patient_id)
    out: list[dict] = []
    for i, proc in enumerate(procs):
        devices = implant_devices_of_procedure(
            proc, procedure_structural_key(proc, ctx.patient_id, i, occurrence=ranks[i]), ctx.patient_id, ctx.country
        )
        start = str(proc.get("start_datetime") or "")[:10]
        # An operation after the snapshot is not part of the export, nor are its implants.
        if devices and ctx.snapshot_date and start > ctx.snapshot_date:
            report(ctx.patient_id, start)
            continue
        out.extend(devices)
    return out
