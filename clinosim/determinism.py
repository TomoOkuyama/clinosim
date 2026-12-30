"""Bit-reproducible random variates for cross-platform byte-identity.

The problem
-----------

``numpy.random.Generator.beta``, ``.normal``, ``.exponential`` all go
through the platform ``libm`` for ``log`` / ``exp`` / ``pow`` / ``sin`` /
``cos``. These functions are NOT guaranteed to be bit-identical across
CPU architectures — IEEE 754 mandates correct rounding only for basic
arithmetic and ``sqrt``, not for transcendentals. Apple Silicon
Accelerate/Neon differs from x86 glibc at the last few ULP, and that
single-bit drift cascades through the numpy RNG state so the entire
downstream CIF diverges (verified session s88j-late: Mac 41,983 files
vs H100 41,970 files at ``p=10000 s=500``, plus content differences
in every "common" file).

The remedy
----------

This module reimplements Beta / standard-Normal / Exponential variates
using only:

1. ``rng.random()`` — pure integer arithmetic in numpy PCG64, guaranteed
   bit-identical across platforms.
2. ``math.sqrt`` — IEEE 754 mandates correct rounding, bit-identical.
3. ``mpmath.{log, exp, cos, pi}`` at fixed precision — pure Python
   integer arithmetic under the hood; the ``float(mp.log(mp.mpf(x)))``
   round is IEEE 754 mandated, so bit-identical.

Every call consumes only ``rng.random()`` for its source of randomness.
The distribution shape (Marsaglia-Tsang for Gamma, Box-Muller for
Normal, inverse CDF for Exponential) is preserved by the algorithm.

Precision budget
----------------

``mpmath.prec = 128`` (128 bits ≈ 38 decimal digits) provides > 2x the
53-bit float64 significand, so the final ``float()`` round is well
within 0.5 ULP for every reasonable input. Higher precision would be
wasted work; lower risks last-bit drift.

Usage
-----

>>> import numpy as np
>>> from clinosim.determinism import beta, normal, exponential
>>> rng = np.random.default_rng(42)
>>> beta(rng, 2.0, 5.0)       # doctest: +SKIP
0.12974180459274487
>>> normal(rng, mean=0.0, sd=1.0)      # doctest: +SKIP
>>> exponential(rng, mean=1.0)         # doctest: +SKIP

Design constraint
-----------------

**No new tunable constants live in this file.** The ``PRECISION_BITS``
constant sits in ``clinosim/config/determinism.yaml`` (loaded once at
import) per the grand-design principle that tunable numbers live in
external config, not code.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import TYPE_CHECKING

import yaml
from mpmath import cos as _mp_cos  # type: ignore[import-untyped]
from mpmath import log as _mp_log
from mpmath import mp, mpf
from mpmath import pi as _mp_pi
from mpmath import power as _mp_power

if TYPE_CHECKING:
    import numpy as np


_CONFIG_PATH = Path(__file__).resolve().parent / "config" / "determinism.yaml"


def _load_precision_bits() -> int:
    """Load ``mpmath.prec`` from yaml. Fail loud on any parse issue —
    this is a determinism-critical setting, silent fallback would defeat
    the purpose."""
    with open(_CONFIG_PATH, encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    return int(cfg["mpmath_precision_bits"])


mp.prec = _load_precision_bits()
_TWO_PI_FLOAT: float = float(2 * _mp_pi)


# ---------------------------------------------------------------------------
# Bit-reproducible transcendental primitives
# ---------------------------------------------------------------------------


def _log(x: float) -> float:
    """``log(x)`` rounded to nearest float64 via mpmath (bit-identical
    across platforms). ``x`` must be positive."""
    return float(_mp_log(mpf(x)))


def _cos(x: float) -> float:
    """``cos(x)`` rounded to nearest float64 via mpmath (bit-identical)."""
    return float(_mp_cos(mpf(x)))


def _pow(x: float, y: float) -> float:
    """``x ** y`` rounded to nearest float64 via mpmath (bit-identical).
    Integer exponents defer to Python's ``**`` (bit-identical already)."""
    if y == int(y):
        return x ** int(y)
    return float(_mp_power(mpf(x), mpf(y)))


# ---------------------------------------------------------------------------
# Standard variates on top of rng.random()
# ---------------------------------------------------------------------------


def _standard_normal(rng: np.random.Generator) -> float:
    """Box-Muller standard normal variate. Consumes 2 ``rng.random()``
    calls per variate (the second Box-Muller output is discarded — we
    prioritize algorithmic simplicity over one-call efficiency).

    Rejection: if ``u1 == 0`` (probability 2^-53), we substitute a tiny
    positive value so ``log`` does not diverge. This preserves the
    RNG-shape invariant (still 2 draws per call)."""
    u1 = float(rng.random())
    u2 = float(rng.random())
    if u1 <= 0.0:
        u1 = 1e-300
    return math.sqrt(-2.0 * _log(u1)) * _cos(_TWO_PI_FLOAT * u2)


def _standard_gamma(rng: np.random.Generator, shape: float) -> float:
    """Marsaglia-Tsang standard gamma variate for ``shape > 0``. Consumes
    a variable number of ``rng.random()`` calls (rejection loop; each
    iteration takes 3-4 draws). Determinism is preserved because the
    accepted iteration is a pure function of the draws.

    Boost for ``shape < 1`` uses the well-known ``G(k) = G(k+1) *
    U^(1/k)`` identity."""
    if shape <= 0.0:
        raise ValueError(f"shape must be positive, got {shape!r}")
    if shape < 1.0:
        # Boost trick — one extra U draw
        u = float(rng.random())
        return _standard_gamma(rng, shape + 1.0) * _pow(u, 1.0 / shape)
    d = shape - 1.0 / 3.0
    c = 1.0 / math.sqrt(9.0 * d)
    while True:
        x = _standard_normal(rng)
        v = 1.0 + c * x
        if v <= 0.0:
            continue
        v = v * v * v  # integer exponent — bit-identical
        u = float(rng.random())
        # Marsaglia-Tsang squeeze then log test
        if u < 1.0 - 0.0331 * (x * x) * (x * x):
            return d * v
        if _log(u) < 0.5 * x * x + d * (1.0 - v + _log(v)):
            return d * v


# ---------------------------------------------------------------------------
# Public API — matches numpy.random.Generator method signatures
# ---------------------------------------------------------------------------


def beta(rng: np.random.Generator, a: float, b: float) -> float:
    """Bit-reproducible ``Beta(a, b)`` variate. Drop-in replacement for
    ``rng.beta(a, b)`` when cross-platform byte-identity matters."""
    x = _standard_gamma(rng, a)
    y = _standard_gamma(rng, b)
    return x / (x + y)


def normal(rng: np.random.Generator, mean: float = 0.0, sd: float = 1.0) -> float:
    """Bit-reproducible ``Normal(mean, sd)`` variate. Drop-in replacement
    for ``rng.normal(mean, sd)`` when cross-platform byte-identity
    matters."""
    return mean + sd * _standard_normal(rng)


def exponential(rng: np.random.Generator, mean: float = 1.0) -> float:
    """Bit-reproducible ``Exponential(mean)`` variate via inverse CDF.
    Drop-in replacement for ``rng.exponential(mean)`` when cross-platform
    byte-identity matters."""
    u = float(rng.random())
    if u >= 1.0:
        u = 1.0 - 1e-300
    return -mean * _log(1.0 - u)


# ---------------------------------------------------------------------------
# RNG proxy — one wrap covers every downstream call
# ---------------------------------------------------------------------------


class _DeterministicRngProxy:
    """Transparent wrapper around ``numpy.random.Generator``. Every method
    other than ``beta`` / ``normal`` / ``exponential`` delegates to the
    underlying generator. Those (and ``standard_normal``) route through the
    bit-reproducible variate functions in this module.

    Two design choices:

    * ``__getattr__`` delegation covers the long tail (``choice``,
      ``integers``, ``random``, ``permutation``, ``bytes``, ...) without
      enumerating them.
    * The overridden methods keep the same *signature* as
      ``numpy.random.Generator`` (``rng.normal(loc, scale)`` etc.) so
      callers don't need to change. Scalar-only — if a call site ever
      needs ``size=``, add a real ``np.random.Generator`` fallback in
      the override.
    """

    __slots__ = ("_rng",)

    def __init__(self, rng: np.random.Generator) -> None:
        self._rng = rng

    def beta(self, a: float, b: float) -> float:
        return beta(self._rng, a, b)

    def normal(self, loc: float = 0.0, scale: float = 1.0) -> float:
        return normal(self._rng, loc, scale)

    def exponential(self, scale: float = 1.0) -> float:
        return exponential(self._rng, scale)

    def standard_normal(self) -> float:
        return normal(self._rng, 0.0, 1.0)

    def __getattr__(self, name: str):
        # Called only for names not found normally. Unpickling builds the object without ``_rng`` and looks up
        # ``__setstate__`` first; delegating then would recurse forever (Issue #5145).
        if name == "_rng":
            raise AttributeError(name)
        return getattr(self._rng, name)

    def __repr__(self) -> str:
        return f"_DeterministicRngProxy({self._rng!r})"


def default_rng(seed: int | None = None) -> _DeterministicRngProxy:
    """Bit-reproducible drop-in for ``numpy.random.default_rng(seed)``.
    The returned object quacks like a ``numpy.random.Generator`` but its
    ``beta`` / ``normal`` / ``exponential`` methods produce byte-identical
    output across CPU architectures (Mac ARM vs x86 Linux)."""
    import numpy as np

    return _DeterministicRngProxy(np.random.default_rng(seed))


# ---------------------------------------------------------------------------
# SHA-based RNG-neutral primitives (META #1633 P4 consolidation)
# ---------------------------------------------------------------------------
#
# These do NOT go through the numpy variate pipeline — they derive a
# deterministic quantile from a salted SHA-256 hash so the master
# simulation RNG stream is not consumed (byte-identity preserved for
# cohorts where the decision does not fire). The salt is typically
# ``f"<module salt>|<person_id>"`` or ``f"<encounter_id>|<module>|<version>"``;
# anything stable per the decision point works.


def sha_quantile(salt: str, byte_offset: int = 0, byte_count: int = 8) -> float:
    """Return a deterministic uniform-[0, 1) quantile from a SHA-256
    hash of ``salt``, taking ``byte_count`` bytes starting at
    ``byte_offset``.

    Defaults produce an 8-byte (2^64 resolution) quantile from the
    hash prefix — matches the inline implementations previously
    duplicated in ``modules/metabolic/engine.py`` and
    ``simulator/helpers.py``. The offset parameter allows multiple
    independent quantiles to be drawn from one salt without
    re-hashing (the full digest is 32 bytes).
    """
    import hashlib

    h = hashlib.sha256(salt.encode()).digest()
    slot = h[byte_offset : byte_offset + byte_count]
    span = 1 << (8 * byte_count)
    return int.from_bytes(slot, "big") / span


def sha_index(salt: str, n: int, byte_count: int = 8) -> int:
    """Return a deterministic index in ``[0, n)`` from a SHA-256 hash of
    ``salt``: the first ``byte_count`` bytes of the digest, big-endian,
    modulo ``n``. RNG-neutral like the other ``sha_*`` helpers; use it to
    pick one entry of a fixed list (a phrase variant, a catalog row)."""
    import hashlib

    if n <= 0:
        raise ValueError(f"sha_index needs n > 0, got {n}")
    digest = hashlib.sha256(salt.encode()).digest()
    return int.from_bytes(digest[:byte_count], "big") % n


def select_sha_bernoulli(salt: str, probability: float) -> bool:
    """Return ``True`` iff :func:`sha_quantile` of ``salt`` falls
    below ``probability``.

    RNG-neutral — does not touch any master simulation RNG stream.
    Short-circuits on ``probability <= 0.0`` (always False) and
    ``probability >= 1.0`` (always True) so an upstream rounding
    that pushes the probability out of ``(0, 1)`` is handled
    without pulling the hash.
    """
    if probability <= 0.0:
        return False
    if probability >= 1.0:
        return True
    return sha_quantile(salt) < probability


def sha_normal(salt: str, mean: float = 0.0, sd: float = 1.0) -> float:
    """Return a deterministic normal variate from a SHA-256 hash of ``salt``
    (Box-Muller on two independent :func:`sha_quantile` slots, through the
    cross-platform ``_log`` / ``_cos``). RNG-neutral like the other ``sha_*``
    helpers (Issue #2815)."""
    u1 = sha_quantile(salt, 0)
    u2 = sha_quantile(salt, 8)
    if u1 <= 0.0:
        u1 = 1e-300
    return mean + sd * math.sqrt(-2.0 * _log(u1)) * _cos(_TWO_PI_FLOAT * u2)


def sha_lognormal(salt: str, median: float, sigma: float) -> float:
    """Return a deterministic log-normal variate with the given ``median`` and
    log-scale ``sigma`` from a SHA-256 hash of ``salt`` (:func:`sha_normal`
    through the cross-platform ``_pow``). RNG-neutral like the other ``sha_*``
    helpers."""
    if median <= 0.0 or sigma < 0.0:
        raise ValueError(f"sha_lognormal needs median > 0 and sigma >= 0, got {median}, {sigma}")
    return median * _pow(math.e, sha_normal(salt, 0.0, sigma))


def sha_weighted_choice(salt: str, choices: tuple[str, ...], weights: tuple[float, ...]) -> str:
    """Deterministic weighted choice from a SHA-salted quantile.

    RNG-neutral. If the total weight is zero (or negative) the first
    option is returned as a defensive fallback. The last option is
    returned if cumulative-weight comparison undershoots due to
    floating-point rounding at the right endpoint.
    """
    total = float(sum(weights))
    if total <= 0.0:
        return choices[0]
    u = sha_quantile(salt) * total
    acc = 0.0
    for c, w in zip(choices, weights, strict=False):
        acc += float(w)
        if u < acc:
            return c
    return choices[-1]
