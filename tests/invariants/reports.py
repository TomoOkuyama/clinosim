"""Report invariants: a report, its requests and its results (Issue #4043).

A report is a DiagnosticReport in FHIR; in CIF a lab result is its own report
and an imaging study and a culture are one each (``cif.RecordView.reports``), so
the rules hold on both layers. They guard the FHIR grouping of results into
reports (lab-orders-and-results spec §4, encounter-lifecycle-and-export spec §6).

* ``report.before_order`` - a lab or culture report is not effective (collected)
  before a request it is ``basedOn`` was placed (ServiceRequest before
  DiagnosticReport); an imaging report is effective when its study started,
  which ``sequence.study_before_order`` checks.
* ``report.before_result`` - a report is not issued before one of its results.
* ``report.result_before_specimen`` - a result is not effective before its
  specimen was collected.
* ``report.encounters_mixed`` - every result and every request of a report lie
  in the Encounter of the report.
"""

from __future__ import annotations

from collections.abc import Iterator

from tests.invariants.cif import RecordView, iso, parse_time
from tests.invariants.registry import Invariant, Violation, register_invariant


def report_violations(view: RecordView) -> Iterator[Violation]:
    for report in view.reports:
        eid = report.encounter_id or view.primary_id
        collected = report.effective or report.issued
        for oid in report.order_ids:
            order = view.orders.get(oid)
            if order is None:
                continue
            ordered = parse_time(order.get("ordered_datetime"))
            item = f"{report.label} order {oid}"
            if report.kind != "imaging" and collected is not None and ordered is not None and collected < ordered:
                yield Violation("report.before_order", eid, item, iso(collected), f">= {iso(ordered)}")
            order_eid = str(order.get("encounter_id") or "")
            if order_eid and report.encounter_id and order_eid != report.encounter_id:
                at = ordered or collected
                yield Violation("report.encounters_mixed", eid, item, iso(at) if at else "", f"encounter {eid}")
        for result in report.results:
            item = f"{report.label} result {result.result_id}"
            if report.issued is not None and result.issued is not None and report.issued < result.issued:
                yield Violation("report.before_result", eid, item, iso(report.issued), f">= {iso(result.issued)}")
            for collected_at in result.specimen_collected:
                if result.effective is not None and result.effective < collected_at:
                    yield Violation(
                        "report.result_before_specimen", eid, item, iso(result.effective), f">= {iso(collected_at)}"
                    )
            if result.encounter_id and report.encounter_id and result.encounter_id != report.encounter_id:
                at = result.effective or result.issued
                yield Violation("report.encounters_mixed", eid, item, iso(at) if at else "", f"encounter {eid}")


def _only(rule: str):
    def run(view: RecordView) -> Iterator[Violation]:
        return (v for v in report_violations(view) if v.rule == rule)

    return run


for _rule, _desc in (
    ("report.before_order", "a report is collected before a request it is based on"),
    ("report.before_result", "a report is issued before one of its results"),
    ("report.result_before_specimen", "a result is effective before its specimen was collected"),
    ("report.encounters_mixed", "a result or a request of a report lies in another encounter"),
):
    register_invariant(Invariant(_rule, _desc, _only(_rule)))
