"""One module per new record invariant (Issue #4401).

A module here that calls ``register_invariant`` next to its check function is
found by ``registry.load_rule_modules()`` when ``tests.invariants`` is
imported: no shared file lists it and ``baseline.json`` needs no line for it
while the rule has no violation (a rule the baseline does not name reads as 0).
The rule families written before this package (``temporal``, ``medication``,
``labs``, ``reports``) stay where they are.
"""
