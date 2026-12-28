"""The extract of a record gives the patient's other records all they read of it (Issue #5273)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from clinosim.modules.document.narrative.passes import TemplateNarrativePass
from clinosim.modules.output.cif_writer import write_cif
from clinosim.modules.output.fhir_r4.export_facts import gather_export_facts
from clinosim.simulator.engine import run_beta
from clinosim.simulator.state.record_extract import record_extract
from clinosim.types.config import SimulatorConfig

END = "2025-12-31"


@pytest.mark.parametrize("country", ["US", "JP"])
def test_extracts_stand_for_the_records(country: str, tmp_path: Path) -> None:
    """The facts and the notes made from the extracts are those made from the record files."""
    config = SimulatorConfig(
        catchment_population=150,
        time_range=("2024-07-01", END),
        random_seed=42,
        country=country,
        snapshot_date=END,
        jp_insurance_numbers=country == "JP",
    )
    write_cif(run_beta(config), str(tmp_path))
    files = sorted((tmp_path / "structural" / "patients").glob("*.json"))
    records = {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in files}
    extracts = {key: record_extract(record) for key, record in records.items()}

    assert gather_export_facts(extracts.items, country, END) == gather_export_facts(records.items, country, END)
    for version, given in (("files", None), ("extracts", extracts)):
        TemplateNarrativePass(str(tmp_path), version, country=country, extracts=given).run()
    notes = [
        {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*.json")}
        for root in (tmp_path / "narratives" / v / "documents" for v in ("files", "extracts"))
    ]
    assert notes[0]
    assert notes[0] == notes[1]
    assert len(json.dumps(extracts)) < len(json.dumps(records)) / 5
