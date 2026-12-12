"""Device enricher: for each inpatient encounter of each record it places devices and stores the
device records in the record's extensions. Placement is deterministic and draws no random number.
The hospital-acquired-infection enricher reads these records.

Device enricher (AD-55 Module, AD-56 post_records).

Walks every CIFPatientRecord, calls place_devices_for_encounter for each
inpatient encounter, and writes list[DeviceRecord] under
extensions["device"]. Placement is deterministic and draws no RNG
(``ENRICHER_SEED_OFFSETS["device"]`` stays reserved, #2208). The hai enricher
consumes extensions["device"].
"""

from __future__ import annotations

from clinosim.modules._shared import get_attr_or_key as _get
from clinosim.modules._shared import get_or_create_container
from clinosim.modules.device.engine import (
    load_devices_config,
    place_devices_for_encounter,
    place_home_devices,
)


def enrich_device(ctx) -> None:
    """post_records enricher entry point.

    For each CIFPatientRecord in ctx.records, evaluates every encounter
    and writes list[DeviceRecord] under extensions["device"] when at least
    one device is placed. Empty patient → no extensions key written.
    """
    cfg = load_devices_config()
    for rec in ctx.records:
        devices = []
        for encounter in _get(rec, "encounters", []) or []:
            devices.extend(place_devices_for_encounter(rec, encounter, cfg))
        devices.extend(place_home_devices(rec, cfg))  # Issue #3837
        if not devices:
            continue
        ext = get_or_create_container(rec, "extensions", dict)
        ext["device"] = devices
