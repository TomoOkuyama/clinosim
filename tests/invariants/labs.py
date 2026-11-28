"""Lab invariant: one analyte per draw (Issue #3983; lab-orders-and-results spec §4, Issue #3869).

``labs.analyte_twice_in_draw`` - a draw is the lab orders of one encounter at
one order (collection) time. An analyte (canonical lab name; a panel order
counts as its components) appears once per draw, except that two different
panels sharing an analyte are two specimens (ABG and BMP both hold HCO3) and
are kept. A stand-alone order of an analyte that a panel of the same draw also
holds, or one analyte twice in one panel or twice stand-alone, is a violation.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator

from clinosim.modules.observation.engine import canonical_lab_name, lab_panel_components
from tests.invariants.cif import RecordView, iso, parse_time
from tests.invariants.registry import Invariant, Violation, register_invariant


def analyte_violations(view: RecordView) -> Iterator[Violation]:
    # (encounter, time) -> analyte -> panel keys of its orders ("" = stand-alone)
    draws: dict[tuple[str, str], dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for o in view.record.get("orders") or []:
        at = parse_time(o.get("ordered_datetime"))
        if o.get("order_type") != "lab" or at is None or o.get("status") == "cancelled":
            continue
        name = str(o.get("display_name") or o.get("order_code") or "")
        analytes = lab_panel_components(name) or [canonical_lab_name(name)]
        panel = str(o.get("panel_key") or "") or (name if lab_panel_components(name) else "")
        for analyte in analytes:
            draws[(str(o.get("encounter_id") or view.primary_id), iso(at))][canonical_lab_name(analyte)].append(panel)
    for (eid, at), analytes in sorted(draws.items()):
        for analyte, panels in sorted(analytes.items()):
            if len(panels) > 1 and ("" in panels or len(set(panels)) < len(panels)):
                yield Violation("labs.analyte_twice_in_draw", eid, f"{analyte}@{at}", at, f"panels {sorted(panels)}")


register_invariant(
    Invariant("labs.analyte_twice_in_draw", "one analyte is ordered twice in one draw", analyte_violations)
)
