"""US Core implantable Device (UDI) and Location / Organization identity (Issue #4832).

An operation's implants become US Core ``us-core-device`` Devices with a GS1 UDI
carrier whose human readable form agrees with the Device fields; the hospital
Organization and every Location carry an identifier, address and phone read from
the locale data. Japanese output is unchanged.
"""

from __future__ import annotations

import re
from datetime import date

import pytest

from clinosim.locale.loader import load_facility_identity
from clinosim.modules.output.fhir_r4.demographics.practitioner import _npi_luhn_check_digit
from clinosim.modules.output.fhir_r4.encounters.facility import _build_facility_bundle
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.procedures.implant_device import (
    _bb_implantable_device,
    gs1_check_digit,
    implant_catalog,
)
from clinosim.modules.output.fhir_r4.procedures.procedures import _build_procedure

pytestmark = pytest.mark.unit

_HRF = re.compile(r"^\(01\)(\d{14})\(11\)(\d{6})\(17\)(\d{6})\(10\)([A-Z0-9]+)(?:\(21\)([A-Z0-9]+))?$")
_HOSPITAL = {"resource_capacity": {"inpatient_beds": 20, "operating_rooms": 2}, "wards": {"cardiology": ["3A"]}}


def _ctx(procs: list[dict], country: str = "US", snapshot: str | None = None) -> BundleContext:
    return BundleContext(
        record={"patient_id": "POP-000001", "procedures": procs},
        country=country,
        roster_map={},
        hospital_config={},
        patient_data={},
        patient_id="POP-000001",
        is_readmission=False,
        prior_encounter_id=None,
        primary_dx_code="",
        admit_dx_code="",
        admit_dx_system="",
        primary_enc_id="",
        patient_sex="male",
        snapshot_date=snapshot,
    )


def _proc(implants: list[str], start: str = "2026-03-10T09:30:00", proc_id: str = "PROC-POP-000001-001") -> dict:
    return {
        "procedure_id": proc_id,
        "encounter_id": "ENC-1",
        "procedure_type": "pacemaker_implant",
        "procedure_code_us": "33208",
        "start_datetime": start,
        "end_datetime": start,
        "implants_used": implants,
    }


def test_gs1_check_digit_matches_the_left_weighted_rule() -> None:
    # A 13-digit body weighted 3, 1, 3, 1, ... from the left (13 digits, odd length) is the same rule as
    # 3, 1, 3, ... from the right; a second formulation guards the first.
    def left_weighted(body: str) -> str:
        total = sum(int(c) * (3 if i % 2 == 0 else 1) for i, c in enumerate(body))
        return str(-total % 10)

    for body in ("0000000000000", "0049000100101", "0049000200301", "1234567890123", "9999999999999"):
        assert gs1_check_digit(body) == left_weighted(body), body
    assert gs1_check_digit("0000000000000") == "0"
    assert gs1_check_digit("0000000000001") == "7"


def test_hospital_npi_is_a_valid_luhn_npi() -> None:
    npi = load_facility_identity("US")["npi"]
    assert re.fullmatch(r"[12]\d{9}", npi)
    assert npi[-1] == _npi_luhn_check_digit(npi[:9])


@pytest.mark.needs_snomed
def test_every_catalog_implant_has_a_valid_gtin_and_a_registered_snomed_code() -> None:
    from clinosim.codes import display

    catalog = implant_catalog()
    assert "drug-eluting stent" in catalog
    for slug, spec in catalog.items():
        gtin = spec.gtin14
        assert len(gtin) == 14 and gtin[-1] == gs1_check_digit(gtin[:13]), slug
        assert display("snomed-ct", spec.snomed_code, "en"), slug
    assert len({s.gtin14 for s in catalog.values()}) == len(catalog)


def test_every_op_implant_localization_key_has_a_device_entry() -> None:
    from clinosim.locale.loader import load_narrative_op_implants

    assert set(load_narrative_op_implants()) <= set(implant_catalog())


def test_udi_hrf_agrees_with_the_device_fields() -> None:
    devices = _bb_implantable_device(_ctx([_proc(["pacemaker generator", "pacing leads"])]))
    assert len(devices) == 2
    for d in devices:
        carrier = d["udiCarrier"][0]
        m = _HRF.match(carrier["carrierHRF"])
        assert m, carrier["carrierHRF"]
        di, made, expiry, lot, serial = m.groups()
        assert carrier["deviceIdentifier"] == di
        assert d["manufactureDate"] == f"20{made[:2]}-{made[2:4]}-{made[4:]}"
        assert d["expirationDate"] == f"20{expiry[:2]}-{expiry[2:4]}-{expiry[4:]}"
        assert d["lotNumber"] == lot
        assert d["serialNumber"] == serial
        assert d["patient"]["reference"].startswith("Patient/")
        assert d["meta"]["profile"] == ["http://hl7.org/fhir/us/core/StructureDefinition/us-core-device"]
        assert d["type"]["coding"][0]["system"] == "http://snomed.info/sct"
        # the dates are consistent with the implantation day
        assert date.fromisoformat(d["manufactureDate"]) < date(2026, 3, 10) < date.fromisoformat(d["expirationDate"])


def test_unserialized_implant_has_no_serial_and_serialized_has() -> None:
    stent = _bb_implantable_device(_ctx([_proc(["drug-eluting stent"])]))[0]
    pm = _bb_implantable_device(_ctx([_proc(["pacemaker generator"])]))[0]
    assert "serialNumber" not in stent and "(21)" not in stent["udiCarrier"][0]["carrierHRF"]
    assert "serialNumber" in pm and "(21)" in pm["udiCarrier"][0]["carrierHRF"]


def test_deterministic_and_distinct_serials_per_procedure() -> None:
    a = _bb_implantable_device(_ctx([_proc(["pacemaker generator"])]))[0]
    b = _bb_implantable_device(_ctx([_proc(["pacemaker generator"])]))[0]
    c = _bb_implantable_device(_ctx([_proc(["pacemaker generator"], proc_id="PROC-POP-000001-002")]))[0]
    assert a == b
    assert a["id"] != c["id"] and a["serialNumber"] != c["serialNumber"]
    assert re.fullmatch(r"dev-[0-9a-f]{12}", a["id"])


def test_jp_and_unknown_implants_and_future_procedures_emit_nothing() -> None:
    assert _bb_implantable_device(_ctx([_proc(["pacemaker generator"])], country="JP")) == []
    assert _bb_implantable_device(_ctx([_proc(["not a device"])])) == []
    assert _bb_implantable_device(_ctx([_proc([])])) == []
    assert _bb_implantable_device(_ctx([_proc(["pacemaker generator"])], snapshot="2026-03-01")) == []


def test_procedure_links_its_implants_as_focal_devices_in_us_only() -> None:
    proc = _proc(["pacemaker generator", "pacing leads"])
    ids = {d["id"] for d in _bb_implantable_device(_ctx([proc]))}
    us = _build_procedure(proc, "POP-000001", 0, "US")
    assert {f["manipulated"]["reference"] for f in us["focalDevice"]} == {f"Device/{i}" for i in ids}
    assert "focalDevice" not in _build_procedure(proc, "POP-000001", 0, "JP")


def test_us_facility_resources_carry_identity() -> None:
    entries = [e["resource"] for e in _build_facility_bundle(_HOSPITAL, "US")["entry"]]
    ident = load_facility_identity("US")
    org = next(r for r in entries if r["id"] == "hospital-main")
    assert org["identifier"][0] == {
        "use": "official",
        "system": "http://hl7.org/fhir/sid/us-npi",
        "value": ident["npi"],
    }
    assert org["telecom"][0]["value"] == ident["phone"]
    assert org["address"][0]["postalCode"] == ident["postal_code"]
    locs = [r for r in entries if r["resourceType"] == "Location"]
    assert locs
    for loc in locs:
        assert loc["identifier"], loc["id"]
        if "bed" not in loc["id"]:
            assert loc["address"]["city"] == ident["city"], loc["id"]
            assert loc["address"]["state"] == ident["state"]
            assert loc["telecom"][0]["system"] == "phone"
    main = next(r for r in locs if r["id"] == "loc-hospital-main")
    assert {"system": "http://hl7.org/fhir/sid/us-npi", "value": ident["npi"]} in main["identifier"]
    assert main["meta"]["profile"] == ["http://hl7.org/fhir/us/core/StructureDefinition/us-core-location"]


def test_jp_facility_has_no_us_identity() -> None:
    for r in (e["resource"] for e in _build_facility_bundle(_HOSPITAL, "JP")["entry"]):
        if r["resourceType"] == "Location":
            assert "identifier" not in r and "telecom" not in r
            assert not any("us-core" in p for p in r.get("meta", {}).get("profile", []))
