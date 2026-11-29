"""Issue #3988 — importing a submodule of ``clinosim.simulator`` must not load the
whole simulator, and the public names must keep resolving.

``clinosim/simulator/__init__.py`` used to import ``cli``, ``engine`` and
``helpers`` at module level, so ``import clinosim.simulator.<anything>`` ran
the package ``__init__`` first and loaded the daily loop, every pipeline and the
FHIR builder. The five public names are now resolved on first access (PEP 562).

Guards (the sweep that imports every module alone is
``tests/integration/test_every_module_imports_alone_3988.py``):

* importing a leaf simulator module does not load the entry-point modules;
* the five public names resolve on first access and stay in ``__all__``;
* the registries that fill at import time hold the same entries in the same
  order whether or not ``clinosim.simulator`` was imported first.
"""

from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]


def _loaded_after_import(module: str) -> set[str]:
    code = (
        "import sys, json; import importlib; importlib.import_module(sys.argv[1]);"
        "print(json.dumps(sorted(m for m in sys.modules if m == 'clinosim' or m.startswith('clinosim.'))))"
    )
    out = subprocess.run(
        [sys.executable, "-c", code, module],
        cwd=REPO,
        env={**_env(), "PYTHONPATH": str(REPO)},
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return set(json.loads(out))


def _env() -> dict[str, str]:
    import os

    return dict(os.environ)


@pytest.mark.parametrize(
    "leaf",
    ["clinosim.simulator.hospital_ops", "clinosim.simulator.chronic_reconcile", "clinosim.simulator.icu_step_down"],
)
def test_leaf_simulator_module_does_not_load_the_entry_points(leaf):
    loaded = _loaded_after_import(leaf)
    heavy = {m for m in loaded if m.split(".")[-1] in {"cli", "engine", "helpers", "daily_loop"} and "simulator" in m}
    assert not heavy, f"importing {leaf} loaded {sorted(heavy)}"
    assert len(loaded) < 60, f"importing {leaf} loaded {len(loaded)} clinosim modules"


def test_package_import_loads_no_submodule():
    assert _loaded_after_import("clinosim.simulator") == {"clinosim", "clinosim.simulator"}


_PUBLIC_NAMES = ("run_alpha", "run_beta", "run_forced", "main", "load_all_disease_protocols")


def test_public_names_resolve_lazily_and_stay_listed():
    code = textwrap.dedent(
        """
        import json, sys
        import clinosim.simulator as sim
        before = "clinosim.simulator.engine" in sys.modules
        names = %r
        resolved = {n: callable(getattr(sim, n)) for n in names}
        out = {
            "before": before,
            "resolved": resolved,
            "all": sorted(sim.__all__),
            "dir_has": all(n in dir(sim) for n in names),
            "cached": all(n in vars(sim) for n in names),
            "same_object": sim.run_forced is __import__("clinosim.simulator.engine", fromlist=["x"]).run_forced,
        }
        try:
            sim.no_such_name
        except AttributeError:
            out["missing_raises"] = True
        from clinosim.simulator import daily_loop as dl
        out["submodule_import"] = dl.__name__
        print(json.dumps(out))
        """
    ) % (list(_PUBLIC_NAMES),)
    out = json.loads(
        subprocess.run(
            [sys.executable, "-c", code],
            cwd=REPO,
            env={**_env(), "PYTHONPATH": str(REPO)},
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    )
    assert out["before"] is False
    assert all(out["resolved"].values())
    assert out["all"] == sorted(_PUBLIC_NAMES)
    assert out["dir_has"] and out["cached"] and out["same_object"] and out["missing_raises"]
    assert out["submodule_import"] == "clinosim.simulator.daily_loop"


# Fill every import-time registry, then print its contents in registration order
# (the kinds of the country-profile registry are sorted: it is only ever read by
# key, so the order its kinds were first registered in is not behavior).
_REGISTRY_SNAPSHOT = textwrap.dedent(
    """
    import json, sys
    if sys.argv[1] == "eager":
        import clinosim.simulator  # noqa: F401
        import clinosim.simulator.cli  # noqa: F401
    from clinosim import country_profile as cp
    from clinosim.audit import registry as audit_registry
    from clinosim.modules.output import adapter, adapters_builtin  # noqa: F401
    from clinosim.modules.output.fhir_r4 import builder
    from clinosim.simulator import enrichers

    cp.supported_countries()
    for country in sorted(cp.supported_countries()):
        cp.country_profile(country)
    audit_registry.discover()
    enrichers.register_builtin_enrichers()
    q = lambda f: f"{f.__module__}.{f.__qualname__}"
    print(json.dumps({
        "implementations": {k: [[n, q(f)] for n, f in v.items()] for k, v in sorted(cp._REGISTRY.items())},
        "bundle_builders": [q(b) for b in builder._BUNDLE_BUILDERS],
        "output_adapters": list(adapter._ADAPTERS),
        "audit_specs": list(audit_registry.get_registered()),
        "enrichers": [[e.name, e.stage, e.order] for e in enrichers._ENRICHERS.values()],
    }))
    """
)


def _registry_snapshot(mode: str) -> dict:
    out = subprocess.run(
        [sys.executable, "-c", _REGISTRY_SNAPSHOT, mode],
        cwd=REPO,
        env={**_env(), "PYTHONPATH": str(REPO)},
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return json.loads(out.strip().splitlines()[-1])


def test_registries_fill_the_same_with_or_without_the_simulator_imported_first():
    eager = _registry_snapshot("eager")
    alone = _registry_snapshot("alone")
    assert eager["enrichers"], "the enricher registry did not fill"
    assert eager["bundle_builders"] and eager["output_adapters"] and eager["audit_specs"]
    assert eager["implementations"]
    assert alone == eager
