"""Judge the medical-statistics bands over several cohorts (one per seed).

A band judged on one cohort moves whenever any change redraws the later stays
of the shared random stream, so with a few dozen cases a move cannot be told
from a redraw. This module runs ``verify_medical_stats.py`` on each cohort,
reads the ``[OK ]`` / ``[OK-HC]`` / ``[OUT]`` lines, and reports per band the
mean, minimum, median and maximum over the cohorts and the verdict of the median.
``NOISE`` marks a band narrower than the range over the seeds.

Used through ``verify_medical_stats.py --multi <US|JP> <dir> <dir> ...``.
"""

from __future__ import annotations

import re
import statistics
import subprocess
import sys
from pathlib import Path

_NUM = r"[-+]?\d+(?:\.\d+)?"
_LINE = re.compile(
    rf"^\s+\[(?:OK |OK-HC|OUT)\]\s+(?P<name>\S.*?)\s+=\s+(?P<val>{_NUM})(?P<unit>[^\s]*)\s+"
    rf"benchmark\s+(?P<lo>{_NUM})-(?P<hi>{_NUM})[^\s]*"
    rf"(?:\s+hospital-cohort\s+(?P<hlo>{_NUM})-(?P<hhi>{_NUM}))?"
)


def parse_report(text: str) -> dict[str, dict]:
    """Read the band lines of one report into ``{name: {value, low, high, hc}}``.

    ``hc`` is the hospital-cohort range ``(low, high)`` or ``None``. A line
    that does not carry a value and a benchmark range is not a band line and is skipped.
    """
    bands: dict[str, dict] = {}
    for line in text.splitlines():
        m = _LINE.match(line)
        if not m:
            continue
        hc = (float(m["hlo"]), float(m["hhi"])) if m["hlo"] is not None else None
        bands[m["name"]] = {"value": float(m["val"]), "low": float(m["lo"]), "high": float(m["hi"]), "hc": hc}
    return bands


def median_verdict(median: float, low: float, high: float, hc: tuple[float, float] | None) -> str:
    """``OK`` inside the benchmark, ``OK-HC`` inside only the hospital-cohort range, else ``OUT``."""
    if low <= median <= high:
        return "OK"
    if hc is not None and hc[0] <= median <= hc[1]:
        return "OK-HC"
    return "OUT"


def aggregate(reports: list[dict[str, dict]]) -> list[dict]:
    """Per band over the reports: mean, min, median, max, the benchmark and the verdict of the median.

    The benchmark is the mean of the reports' ranges (a range derived from a cohort's ages differs per seed).
    ``noisy`` is true when the values spread over more than the width of that range: one seed's verdict then says
    little.

    A band missing from some report is aggregated over the reports that carry it
    (``n`` says how many). Bands keep the order of their first appearance.
    """
    order: list[str] = []
    for rep in reports:
        for name in rep:
            if name not in order:
                order.append(name)
    rows = []
    for name in order:
        have = [rep[name] for rep in reports if name in rep]
        vals = [b["value"] for b in have]
        med = statistics.median(vals)
        low = statistics.mean(b["low"] for b in have)
        high = statistics.mean(b["high"] for b in have)
        rows.append(
            {
                "name": name,
                "n": len(vals),
                "mean": statistics.mean(vals),
                "min": min(vals),
                "median": med,
                "max": max(vals),
                "low": low,
                "high": high,
                "noisy": max(vals) - min(vals) > high - low,
                "verdict": median_verdict(med, low, high, have[0]["hc"]),
            }
        )
    return rows


def format_table(rows: list[dict], country: str, labels: list[str]) -> str:
    """One line per band: mean, min / median / max, the benchmark and the verdict of the median."""
    out = [f"===== {country} multi-seed ({len(labels)} cohorts: {', '.join(labels)}) =====", ""]
    for r in rows:
        out.append(
            f"  [{r['verdict']:5s}] {r['name']:44s} mean {r['mean']:>8.2f}  min {r['min']:>8.2f}  "
            f"median {r['median']:>8.2f}  max {r['max']:>8.2f}  benchmark {r['low']:g}-{r['high']:g}"
            f"{'  NOISE' if r['noisy'] else ''}"
        )
    out.append("")
    out.append(f"  median OUT: {sum(r['verdict'] == 'OUT' for r in rows)} of {len(rows)} bands")
    out.append(f"  NOISE (band narrower than the range over the seeds): {sum(r['noisy'] for r in rows)} bands")
    return "\n".join(out)


def run_multi(country: str, dirs: list[str]) -> int:
    """Run the single-cohort report on each directory and print the aggregate table."""
    if not dirs:
        sys.exit("usage: verify_medical_stats.py --multi {US|JP} <cohort_dir> [<cohort_dir> ...]")
    script = Path(__file__).resolve().parent / "verify_medical_stats.py"
    reports = []
    for d in dirs:
        res = subprocess.run([sys.executable, str(script), d, country], capture_output=True, text=True, check=True)
        reports.append(parse_report(res.stdout))
    print(format_table(aggregate(reports), country.upper(), [Path(d).name for d in dirs]))
    return 0
