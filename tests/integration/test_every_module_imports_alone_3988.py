"""Issue #3988 — every module of ``clinosim/`` imports alone in a fresh interpreter.

No import-order dependence: a module that only works after another one was
imported (a registry filled by a sibling, a name pulled in through the
``clinosim.simulator`` package ``__init__``) fails here. A forked child per
module; the third-party libraries are imported once by the parent so each child
pays only for ``clinosim``. Lives with the integration tests because the sweep
takes minutes. The cheap guards of the package ``__init__`` are in
``tests/unit/simulator/test_lazy_package_init_3988.py``.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
PACKAGE = REPO / "clinosim"

# Runs in a fresh interpreter. The parent imports the third-party libraries
# once; each child forks from it, imports one clinosim module and reports.
_EACH_MODULE_ALONE = textwrap.dedent(
    """
    import importlib, json, os, sys, traceback
    import numpy, pydantic, yaml  # noqa: F401  (pre-import: children only pay for clinosim)

    names = json.loads(sys.argv[1])
    assert not any(m == "clinosim" or m.startswith("clinosim.") for m in sys.modules)
    failures = {}
    for name in names:
        r, w = os.pipe()
        pid = os.fork()
        if pid == 0:
            os.close(r)
            code = 0
            try:
                importlib.import_module(name)
            except BaseException:
                code = 1
                os.write(w, traceback.format_exc().encode()[-1500:])
            os._exit(code)
        os.close(w)
        msg = b""
        while chunk := os.read(r, 4096):
            msg += chunk
        os.close(r)
        _, status = os.waitpid(pid, 0)
        if status != 0:
            failures[name] = msg.decode(errors="replace") or f"exit status {status}"
    print(json.dumps(failures))
    """
)


def _module_names() -> list[str]:
    names = []
    for path in sorted(PACKAGE.rglob("*.py")):
        parts = list(path.relative_to(REPO).with_suffix("").parts)
        if parts[-1] == "__main__":
            continue
        if parts[-1] == "__init__":
            parts.pop()
        names.append(".".join(parts))
    return names


@pytest.mark.skipif(not hasattr(os, "fork"), reason="needs os.fork")
def test_every_module_imports_alone_in_a_fresh_interpreter():
    names = _module_names()
    assert len(names) > 400  # the walk found the package, not a sub-tree
    out = subprocess.run(
        [sys.executable, "-c", _EACH_MODULE_ALONE, json.dumps(names)],
        cwd=REPO,
        env={**os.environ, "PYTHONPATH": str(REPO)},
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    failures = json.loads(out.strip().splitlines()[-1])
    assert not failures, "modules that do not import alone:\n" + "\n".join(
        f"{name}\n{trace}" for name, trace in failures.items()
    )
