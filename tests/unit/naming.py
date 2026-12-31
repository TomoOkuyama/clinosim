"""Counter and baseline for the naming ratchet (Issue #5358, naming-spec).

Used by ``tests/unit/repo/test_naming_5358.py``. Reads every Python file and
every YAML file under ``clinosim/`` and the test file names under ``tests/``,
and counts, per rule of ``docs/design-guides/naming-spec.md``, the names that
deviate from the rule. The rule ids are :data:`KINDS`; :data:`RULES` gives the
sentence of each.

The content key is ``<rule>::<qualified name or file name>::<the name>``. For a
Python name the qualified name is the enclosing class / function chain without
the module path, so a moved definition keeps its key; for a YAML key or value it
is the file name without its directory. The committed baseline is
``naming_baseline.json`` in the rename-aware format of
``tests/unit/ratchet_baseline.py``: the total per rule (the only thing compared)
and informational content-keyed entries. The test fails only when a rule's total
exceeds the stored total; a decrease passes without editing the baseline. Print
the current totals, or lower the stored ones (never inside a feature change),
with::

    python -m tests.unit.naming
    python -m tests.unit.naming --write
"""

from __future__ import annotations

import ast
import re
from collections import Counter
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from typing import Any

import yaml

import clinosim
from tests.unit.ratchet_baseline import Ratchet, Scan, content_key, walk_qualified

ROOT = Path(clinosim.__file__).parent
TESTS = Path(__file__).resolve().parents[1]
BASELINE = Path(__file__).with_name("naming_baseline.json")
REGENERATE = "python -m tests.unit.naming --write"

RULES = {
    "predicate_prefix": "A function annotated to return bool reads as a statement: it starts with is_, has_, "
    "can_ or should_, or it holds a third-person verb of PREDICATE_VERBS (first, or after its subject); "
    "one that does work and reports whether it did starts with a verb of ACTION_VERBS",
    "loader_prefix": "A function that reads a YAML file is named load_<what>",
    "draw_verb": "sample_<what> draws with a generator (given, or built from a seed of its arguments), "
    "select_<what> chooses without one; "
    "pick_, draw_, choose_ and roll_ are not used",
    "cache_spelling": "A function without parameters is cached with @cache, never @lru_cache; "
    "the decorator is imported by name (@cache, @lru_cache(maxsize=N)), not written functools.cache",
    "time_field": "A date is <event>_date, a date and time is <event>_datetime; "
    "the bounds of a period are <period>_start / <period>_end",
    "unit_suffix": "A duration ends in _days / _hours / _minutes, a probability in _probability, "
    "a part of a whole in _share, a percentage in _pct; a bound is the prefix min_ / max_",
    "enum_value": "The string value of an Enum member is lower-case snake_case; the enums of EXTERNAL_CODE_ENUMS "
    "hold the codes of a standard, and a verdict is one of VERDICT_VALUES",
    "id_prefix": "The prefix of a record id is upper case; the prefix of a FHIR Resource.id is lower case",
    "counter_path": "A fired-counter path is lower-case snake_case segments joined by dots",
    "error_message": "An error message starts in lower case (or with the file or the value it is about) "
    "and has no final period",
    "yaml_file_name": "A YAML file name is snake_case (a variant is <name>.<variant>.yaml); a file of "
    "clinosim/codes/data named after a code-system key keeps the key's hyphens",
    "yaml_key_synonym": "One key per meaning: min_age / max_age, sources, threshold, M / F for a table by sex",
    "yaml_unit_suffix": "A numeric YAML key follows the unit-suffix rule of Python names",
    "condition_name": "An evaluated condition name is lower-case snake_case; a threshold is the "
    "comparison <variable> <operator> <number>, not a name with _over_ / _under_ / _above_ / _below_",
    "test_file_name": "A test file is test_<subject>.py or test_<subject>_<issue>.py, the issue numbers last",
}
KINDS = tuple(RULES)

PREDICATE_PREFIXES = frozenset({"is", "has", "can", "should"})
# The third-person verbs a statement name may be built on (ventilation_blocks_release). A new statement
# takes a verb of this list; a verb is added here, and to the naming specification, in the same change.
PREDICATE_VERBS = frozenset(
    "addresses agrees allows applies blocks carries changes contains contradicts covers declares detects dies "
    "drops exists fires fits follows generalises gives holds keeps leaves limits looks matches meets merges "
    "names needs overlaps persists prefers qualifies reaches records refines repeats replaces satisfies says "
    "starts states stays supersedes supports takes treats uses waits withholds writes".split()
)
# The verbs of a function that does work and returns whether it did (or what it decided).
ACTION_VERBS = frozenset(
    "add apply assign check claim clip compare defer evaluate extend load log mark place read register "
    "resolve rewrite run sample select".split()
)
YAML_READERS = frozenset({"load_data_yaml", "load_validated_yaml", "safe_load"})
# Enums whose values are the codes of an external standard, kept in the standard's spelling.
EXTERNAL_CODE_ENUMS = frozenset({"ActPriority", "DischargeDisposition"})
# The verdict of a check or a finding, written in upper case in every report.
VERDICT_VALUES = frozenset({"PASS", "WARN", "FAIL", "INFO", "N/A"})
DRAW_VERBS_UNUSED = frozenset({"pick", "draw", "choose", "roll"})
GENERATOR_PARAMS = frozenset({"rng", "generator", "gen"})
DATE_TYPES = frozenset({"date", "datetime.date", "dt.date"})
DATETIME_TYPES = frozenset({"datetime", "datetime.datetime", "dt.datetime"})
# A name that ends in one of these spells a unit or a bound in a form the rule does not use.
UNIT_SUFFIX_DEVIATIONS = re.compile(r"_(min|max|mins|h|hr|hrs|prob|percent|percentage|fraction|frac|proportion)$")
YAML_KEY_SYNONYMS = frozenset({"age_lo", "age_hi", "age_min", "age_max", "references", "cutoff"})
# A table by sex is keyed by the administrative sex code (M / F), and ``sex:`` holds it. The words are the keys
# of a label vocabulary and of the gender-identity answers, which are not tables by sex.
SEX_WORDS = frozenset({"male", "female"})
SEX_WORD_KEY_FILES = frozenset({"narrative_labels.yaml", "sogi_demographics.yaml"})
# The sex of a family member is ``male`` / ``female`` in the record, and these two files are keyed by that value;
# they change with the record value (Issue #5360).
SEX_WORD_RECORD_VALUE_FILES = frozenset({"family_history.yaml", "family_history_prevalence.yaml"})
# Lists of a disease protocol whose ``condition`` is a name an evaluator resolves.
CONDITION_LISTS = frozenset({"modifiers", "risk_factors", "archetype_modifiers"})
_SNAKE = re.compile(r"[a-z0-9_]+")
_COUNTER = re.compile(r"[a-z0-9_]+(\.[a-z0-9_]+)*")
_CONDITION = re.compile(r"[a-z][a-z0-9_]*( (<|<=|>|>=) -?[0-9]+(\.[0-9]+)?)?")
_NAMED_THRESHOLD = re.compile(r"_(over|under|above|below)_[0-9]")
_ISSUE_NOT_LAST = re.compile(r"_\d{3,5}_(?!\d{3,5}[_.])[a-z]")
_YAML_STEM = re.compile(r"[a-z0-9_]+(\.[a-z0-9_]+)?")
_ID_PREFIX = re.compile(r"([A-Za-z]{2,12})-$")

Finding = tuple[str, str, str]  # (rule, qualified name or file name, the deviating name)


def _bare(name: str) -> str:
    return name.lstrip("_")


def _callee(node: ast.Call) -> str:
    f = node.func
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""


def _annotation_type(annotation: ast.expr) -> str:
    """The annotation as text without ``| None`` / ``Optional[...]``."""
    text = ast.unparse(annotation)
    return re.sub(r"\s*\|\s*None|^Optional\[|\]$", "", text)


def _time_field_ok(name: str, is_date: bool) -> bool:
    if name in ("start", "end") or name.endswith(("_start", "_end")):
        return True
    if is_date:
        return name == "date" or name.endswith("_date") or name.startswith("date_of_")
    return name == "datetime" or name.endswith("_datetime")


def _starts_with_a_capitalised_word(text: str) -> bool:
    """True for "Unknown format"; False for "unknown format", "JP-CLINS ..." and a code name ("EventSpec x")."""
    word = re.match(r"[A-Za-z]+", text)
    if not word or not text[:1].isupper() or text[:2].isupper():
        return False
    return not (re.search(r"[a-z][A-Z]", word.group(0)) or text[word.end() : word.end() + 1] in ("_", "."))


def _reads_as_statement(name: str) -> bool:
    words = name.split("_")
    return words[0] in ACTION_VERBS or any(word in PREDICATE_PREFIXES or word in PREDICATE_VERBS for word in words)


_LOOPS = (ast.For, ast.AsyncFor, ast.While, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


def _calls_outside_loops(node: ast.AST) -> Iterator[ast.Call]:
    """The calls of a function body that are not inside a loop: a walk over many files reads each in a loop."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, _LOOPS):
            continue
        if isinstance(child, ast.Call):
            yield child
        yield from _calls_outside_loops(child)


def _function_findings(node: ast.FunctionDef | ast.AsyncFunctionDef, qual: str) -> Iterator[Finding]:
    name = _bare(node.name)
    if not name or (node.name.startswith("__") and node.name.endswith("__")):
        return
    verb = name.split("_", 1)[0]
    params = [a.arg for a in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)]
    plain = [p for p in params if p not in ("self", "cls")]
    if isinstance(node.returns, ast.Name) and node.returns.id == "bool" and not _reads_as_statement(name):
        yield "predicate_prefix", qual, node.name
    own_calls = {_callee(c) for c in ast.walk(node) if isinstance(c, ast.Call)}
    reads_one_file = {_callee(c) for c in _calls_outside_loops(node)} & YAML_READERS
    if reads_one_file and not name.startswith("load_"):
        yield "loader_prefix", qual, node.name
    # A function draws when it takes the generator or builds its own from a seed of its arguments.
    draws = any(p in GENERATOR_PARAMS or p.endswith("_rng") for p in params) or "default_rng" in own_calls
    if verb in DRAW_VERBS_UNUSED or (verb == "sample" and not draws) or (verb == "select" and draws):
        yield "draw_verb", qual, node.name
    for decorator in node.decorator_list:
        text = ast.unparse(decorator)
        head = text.split("(", 1)[0]
        if head.rsplit(".", 1)[-1] not in ("cache", "lru_cache"):
            continue
        if "." in head or (head == "lru_cache" and not plain):
            yield "cache_spelling", qual, f"{node.name}@{text}"
    for param in plain:
        if UNIT_SUFFIX_DEVIATIONS.search(param):
            yield "unit_suffix", f"{qual}.{node.name}" if qual != "<module>" else node.name, param


def _id_prefix_findings(node: ast.JoinedStr, qual: str, fhir: bool) -> Iterator[Finding]:
    if len(node.values) < 2:
        return
    first, second = node.values[0], node.values[1]
    if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
        return
    match = _ID_PREFIX.fullmatch(first.value)
    if not match or not isinstance(second, ast.FormattedValue):
        return
    prefix = match.group(1)
    if (fhir and not prefix.islower()) or (not fhir and not prefix.isupper()):
        yield "id_prefix", qual, prefix


def _message_text(arg: ast.expr) -> str | None:
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
        return arg.value
    if isinstance(arg, ast.JoinedStr):
        return "".join(str(p.value) if isinstance(p, ast.Constant) else "{}" for p in arg.values)
    return None


def python_findings(tree: ast.AST, rel_path: str) -> Iterator[Finding]:
    """The deviations of one parsed Python file (``rel_path`` relative to the package)."""
    fhir = "fhir_r4/" in rel_path or rel_path.endswith("fhir_emit.py")
    for node, qual in walk_qualified(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield from _function_findings(node, qual)
        elif isinstance(node, ast.ClassDef):
            if any("Enum" in ast.unparse(b) for b in node.bases) and node.name not in EXTERNAL_CODE_ENUMS:
                for stmt in node.body:
                    value = stmt.value if isinstance(stmt, ast.Assign) else None
                    if isinstance(value, ast.Constant) and isinstance(value.value, str):
                        if value.value and value.value not in VERDICT_VALUES and not _SNAKE.fullmatch(value.value):
                            yield "enum_value", f"{qual}.{node.name}" if qual != "<module>" else node.name, value.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            name, kind = node.target.id, _annotation_type(node.annotation)
            if kind in DATE_TYPES | DATETIME_TYPES and not _time_field_ok(name.lower(), kind in DATE_TYPES):
                yield "time_field", qual, name
            if UNIT_SUFFIX_DEVIATIONS.search(name.lower()):
                yield "unit_suffix", qual, name
        elif isinstance(node, ast.Assign) and qual == "<module>":
            for target in node.targets:
                if isinstance(target, ast.Name) and UNIT_SUFFIX_DEVIATIONS.search(target.id.lower()):
                    yield "unit_suffix", qual, target.id
        elif isinstance(node, ast.JoinedStr):
            yield from _id_prefix_findings(node, qual, fhir)
        elif isinstance(node, ast.Call) and _callee(node) in ("count", "count_each") and node.args:
            first = node.args[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                if isinstance(node.func, ast.Name) and not _COUNTER.fullmatch(first.value):
                    yield "counter_path", qual, first.value
        elif isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call) and node.exc.args:
            text = _message_text(node.exc.args[0])
            if text and (_starts_with_a_capitalised_word(text) or text.rstrip().endswith(".")):
                yield "error_message", qual, text[:60]


def _walk_yaml(obj: Any, file_name: str, parent: str = "", disease: bool = False) -> Iterator[Finding]:
    if isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(key, str):
                if key in YAML_KEY_SYNONYMS:
                    yield "yaml_key_synonym", file_name, key
                if key in SEX_WORDS and file_name not in SEX_WORD_KEY_FILES | SEX_WORD_RECORD_VALUE_FILES:
                    yield "yaml_key_synonym", file_name, key
                if (
                    key == "sex"
                    and isinstance(value, str)
                    and value in SEX_WORDS
                    and file_name not in SEX_WORD_RECORD_VALUE_FILES
                ):
                    yield "yaml_key_synonym", file_name, f"sex: {value}"
                numeric = isinstance(value, (int, float)) and not isinstance(value, bool)
                if numeric and _SNAKE.fullmatch(key) and UNIT_SUFFIX_DEVIATIONS.search(key):
                    yield "yaml_unit_suffix", file_name, key
                if disease and key == "condition" and parent in CONDITION_LISTS and isinstance(value, str):
                    if not _CONDITION.fullmatch(value) or _NAMED_THRESHOLD.search(value):
                        yield "condition_name", file_name, value
            yield from _walk_yaml(value, file_name, str(key), disease)
    elif isinstance(obj, list):
        for item in obj:
            yield from _walk_yaml(item, file_name, parent, disease)


def yaml_findings(path: Path, root: Path) -> Iterator[Finding]:
    """The deviations of one YAML file under ``root``: its name, its keys and its condition names."""
    rel = path.relative_to(root).as_posix()
    if not _YAML_STEM.fullmatch(path.stem) and not rel.startswith("codes/data/"):
        yield "yaml_file_name", path.parent.name, path.name
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    try:
        data = yaml.load(path.read_text(encoding="utf-8"), Loader=loader)  # noqa: S506 - a safe loader
    except yaml.YAMLError:
        return
    yield from _walk_yaml(data, path.name, disease="disease/reference_data/" in rel)


def test_file_findings(tests: Path) -> Iterator[Finding]:
    for path in sorted(tests.rglob("test_*.py")):
        if _ISSUE_NOT_LAST.search(path.name):
            yield "test_file_name", path.parent.name, path.name


def scan(root: Path, tests: Path | None = None) -> Scan:
    """Per rule, the count of each content key under ``root`` (a ``clinosim`` package directory)."""
    out: Scan = {k: Counter() for k in KINDS}
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for kind, qual, name in python_findings(tree, path.relative_to(root).as_posix()):
            out[kind][content_key(kind, qual, name)] += 1
    for path in sorted(root.rglob("*.yaml")):
        for kind, qual, name in yaml_findings(path, root):
            out[kind][content_key(kind, qual, name)] += 1
    if tests is not None:
        for kind, qual, name in test_file_findings(tests):
            out[kind][content_key(kind, qual, name)] += 1
    return out


@cache
def current_scan() -> Scan:
    return scan(ROOT, TESTS)


RATCHET = Ratchet(kinds=KINDS, baseline=BASELINE, regenerate=REGENERATE)
totals = RATCHET.totals
baseline_from = RATCHET.baseline_from
load_baseline = RATCHET.load_baseline
compare = RATCHET.compare
lowered_baseline = RATCHET.lowered_baseline


def main(argv: list[str] | None = None) -> int:
    return RATCHET.main(argv, current_scan, __doc__.splitlines()[0])


if __name__ == "__main__":
    raise SystemExit(main())
