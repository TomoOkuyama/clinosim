"""Japanese output carries no SNOMED CT coding; US output keeps it (Issue #4946).

Covers the rule file (``locale/jp/code_mapping_snomed.yaml``), the rewrite pass of the FHIR export and one
small generated Japanese cohort.
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

from clinosim.codes import code_exists
from clinosim.codes.fetched import FetchedContentMissingError
from clinosim.locale.snomed_policy import load_snomed_policy, snomed_concept_label, snomed_text
from clinosim.modules.output.fhir_r4.post_process.snomed_policy import apply_country_snomed_policy, snomed_free_for

pytestmark = pytest.mark.unit

SNOMED = "http://snomed.info/sct"


def test_country_feature() -> None:
    assert snomed_free_for("JP")
    assert not snomed_free_for("US")


def test_every_japanese_code_exists() -> None:
    policy = load_snomed_policy("JP")
    assert policy.by_id
    try:
        for concept in policy.by_id.values():
            for jp in (concept.jp, *concept.jp_at.values()):
                if jp is not None:
                    assert code_exists(jp.system, jp.code), (concept.slug, jp)
    except FetchedContentMissingError:
        pytest.skip("the JP packages are not fetched")


def test_every_emitted_identifier_has_a_concept() -> None:
    from clinosim.codes.snomed import snomed_map

    policy = load_snomed_policy("JP")
    missing = [
        code
        for kind in ("route", "abo", "rh", "severity", "encounter_type", "oxygen_device")
        for code in snomed_map(kind).values()
        if policy.concept(str(code)) is None
    ]
    assert not missing


@pytest.mark.needs_snomed
def test_wording_is_own_japanese() -> None:
    assert snomed_concept_label("26643006", "JP", "ja") == "経口"
    assert snomed_text("26643006", "ja") == "経口"
    assert snomed_text("26643006", "en")  # the English SNOMED display


def _resource() -> dict:
    return {
        "resourceType": "MedicationRequest",
        "dosageInstruction": [{"route": {"coding": [{"system": SNOMED, "code": "26643006", "display": "Oral route"}]}}],
    }


def test_japanese_resource_is_rewritten() -> None:
    res = _resource()
    apply_country_snomed_policy(res, "JP")
    assert SNOMED not in json.dumps(res)
    assert res["dosageInstruction"][0]["route"]["text"] == "経口"


def test_us_resource_is_untouched() -> None:
    res = _resource()
    before = copy.deepcopy(res)
    apply_country_snomed_policy(res, "US")
    assert res == before


def test_small_japanese_cohort_has_no_snomed_coding(tmp_path: Path) -> None:
    out = tmp_path / "jp"
    run = subprocess.run(
        [
            sys.executable,
            "-m",
            "clinosim.simulator.cli",
            "simulate",
            "--country",
            "JP",
            "-p",
            "12",
            "-s",
            "42",
            "--end",
            "2026-06-30",
            "--format",
            "fhir-r4",
            "-o",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0, run.stderr[-800:]
    files = list(out.rglob("*.ndjson")) + list(out.rglob("*.json"))
    assert files
    offenders = [str(f) for f in files if SNOMED in f.read_text(encoding="utf-8")]
    assert not offenders
