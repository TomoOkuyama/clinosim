"""No simulation module may read the run's end date.

The simulation must give the same records however far the run extends, so the
end date (the snapshot date, the second element of ``time_range``) is read only
where it is output-side or setup: the output view, the writers, the loop
bounds, the command line, and the enrichers that run after the view.

The patterns catch the named end-date fields, ``time_range[-1]`` / ``[1]`` and a two-name tuple unpack of
``time_range``. They do not follow an alias (``tr = tuple(config.time_range)`` then ``tr[1]``): a read through an
alias is for review to catch.
"""

from __future__ import annotations

import io
import re
import tokenize
from pathlib import Path

import pytest

PATTERN = re.compile(
    r"snapshot_date|snapshot_dt|snapshot_end_of_day|time_range\[\s*-?1\s*\]|sim_window\(|\.cutoff\b"
    r"|\w+\s*,\s*\w+\s*=\s*[\w.]*time_range\b"  # a tuple-unpack read: ``_, end = config.time_range``
)

ROOT = Path(__file__).resolve().parents[3]

ALLOWED = {
    "clinosim/modules/output/": "FHIR/CSV/CIF writers and summaries render the view as of the end date",
    "clinosim/simulator/snapshot_view.py": "the output view: cuts the finished records at the end date",
    "clinosim/simulator/engine.py": "loop bounds, stop_date and finish_run, which applies the view",
    "clinosim/simulator/state/engine_state.py": "restore to a new end date: sets the configuration's end, a setup step",
    "clinosim/simulator/_setup.py": "derives the loop bounds from the time range",
    "clinosim/simulator/cli_": "command-line parsing of the end date",
    "clinosim/simulator/memoize.py": "previous-snapshot cache manifest (the snapshot a cached run was taken at)",
    "clinosim/simulator/encounter_setup.py": "defines snapshot_end_of_day, the helper finish_run's view uses",
    "clinosim/simulator/enumerate.py": "passes a fixed base date to an enumeration config; no run is cut",
    "clinosim/types/": "config and metadata fields that carry the date",
    "clinosim/modules/hai/snapshot.py": "cut_at_snapshot, called by the output view (snapshot_view.py) only",
    "clinosim/modules/antibiotic/audit.py": "the audit builds its own configs (a fixed snapshot or none)",
    # POST_RECORDS enrichers run after the view, as of the end date:
    "clinosim/modules/immunization/enricher.py": "POST_RECORDS: vaccination history as of the end date",
    "clinosim/modules/health_checkup/engine.py": "POST_RECORDS: checkups dated in the run window, to the end date",
}


def _code_lines(path: Path):
    """Yield (line number, line) of ``path`` with comments and docstrings blanked out.

    Ordinary string literals stay: ``getattr(cfg, "snapshot_date")`` is a read.
    """
    src = path.read_text(encoding="utf-8")
    lines = src.splitlines()
    blank: dict[int, list[tuple[int, int]]] = {}
    previous = tokenize.NEWLINE
    for tok in tokenize.generate_tokens(io.StringIO(src).readline):
        if tok.type == tokenize.COMMENT or (
            tok.type == tokenize.STRING and previous in (tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT)
        ):
            (sr, sc), (er, ec) = tok.start, tok.end
            for r in range(sr, er + 1):
                a = sc if r == sr else 0
                b = ec if r == er else len(lines[r - 1])
                blank.setdefault(r, []).append((a, b))
        if tok.type not in (tokenize.NL, tokenize.COMMENT):
            previous = tok.type
    for n, line in enumerate(lines, 1):
        chars = list(line)
        for a, b in blank.get(n, []):
            for i in range(a, min(b, len(chars))):
                chars[i] = " "
        yield n, "".join(chars)


@pytest.mark.unit
def test_no_simulation_module_reads_the_end_date():
    offenders = []
    for path in sorted((ROOT / "clinosim").rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        if any(rel.startswith(a) for a in ALLOWED):
            continue
        for n, line in _code_lines(path):
            if PATTERN.search(line):
                offenders.append(f"{rel}:{n}: {line.strip()}")
    assert offenders == []
