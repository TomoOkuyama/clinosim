"""Device module: places intensive-care devices (central venous catheter, urinary catheter,
ventilator) for inpatient encounters. It adds the device records of the generated data.

Background: AD-55.
"""

from __future__ import annotations

from clinosim.modules.device.engine import (
    load_devices_config,
    place_devices_for_encounter,
)

__all__ = ["load_devices_config", "place_devices_for_encounter"]
