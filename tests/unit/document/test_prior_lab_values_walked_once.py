"""prior_lab_values walks a note's earlier results once per context and list
(a maintenance-dialysis patient has thousands of them and the outpatient SOAP
asks once per lab group); a changed list or note time is walked afresh."""

from datetime import datetime
from types import SimpleNamespace

from clinosim.modules.document.narrative import _outpatient_results as mod


def _lab(name: str, value: float, at: str) -> dict:
    return {"lab_name": name, "value": value, "unit": "mg/dL", "result_datetime": at}


def _ctx(prior: list, own: list | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        prior_lab_results=prior, lab_results=own or [], authored_datetime=datetime(2026, 3, 1, 9), encounter=None
    )


def test_walked_once_per_context(monkeypatch) -> None:
    calls = []
    real = mod._walk_prior_lab_values
    monkeypatch.setattr(mod, "_walk_prior_lab_values", lambda labs, cutoff: calls.append(1) or real(labs, cutoff))
    ctx = _ctx([_lab("Creatinine", 1.1, "2026-01-05T08:00:00")])
    first = mod.prior_lab_values(ctx)
    for _ in range(5):
        assert mod.prior_lab_values(ctx) == first
    assert len(calls) == 1
    mod.prior_lab_values(ctx, include_own=True)
    assert len(calls) == 2


def test_changed_inputs_are_walked_again() -> None:
    ctx = _ctx([_lab("Creatinine", 1.1, "2026-01-05T08:00:00")])
    before = mod.prior_lab_values(ctx)
    ctx.prior_lab_results = [_lab("Creatinine", 2.3, "2026-02-05T08:00:00")]
    after = mod.prior_lab_values(ctx)
    assert before != after
    ctx.authored_datetime = datetime(2026, 1, 1)
    assert mod.prior_lab_values(ctx) == {}


def test_caller_mutation_does_not_leak() -> None:
    ctx = _ctx([_lab("Creatinine", 1.1, "2026-01-05T08:00:00")])
    mod.prior_lab_values(ctx)["x"] = (0, None, "")
    assert "x" not in mod.prior_lab_values(ctx)
