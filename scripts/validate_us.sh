#!/usr/bin/env bash
#
# validate_us.sh — US FHIR (US Core) プロファイル適合性検証ブリッジ
#                  (S115, Issue #1418 Phase 3)
#
# 目的:
#   clinosim の US 出力 (FHIR R4 NDJSON) を HL7 公式 FHIR Validator と
#   US Core IG に対して検証する。JP 側 (`validate_jp.sh`) の mirror。
#
# 使い方:
#   # 単純実行 (validator jar 未設定なら sample 抽出まで、validation skip):
#   ./scripts/validate_us.sh
#
#   # 実際に validator を回す (推奨):
#   clinosim terminology fetch --country us --with-validation
#   VALIDATOR_JAR=$(clinosim terminology validator --country us --jar) ./scripts/validate_us.sh
#
# 環境変数:
#   VALIDATOR_JAR              HL7 公式 validator jar のパス。未設定なら
#                              サンプル生成 + 検証手順出力のみ (skip)。
#   CLINOSIM_US_VAL_POPULATION 生成 population (default 100)
#   CLINOSIM_US_VAL_SEED       乱数 seed (default 42)
#   CLINOSIM_US_VAL_END        snapshot date (default 2026-06-30)
#   CLINOSIM_US_VAL_HOME       validator の package cache (HOME/.fhir/packages) の置き場 (default $HOME)
#   CLINOSIM_US_VAL_STRICT     "1" のとき検証サンプル 0 件を fail に
#
# jar と US Core package の URL / version / SHA256 は clinosim/codes/sources.yaml
# が唯一の出所で、`clinosim terminology fetch` が検証して取得する (Issue #4815)。
#
# 検証範囲:
#   US Core の主要 must-support profile に対してサンプル 1 件ずつ:
#     - us-core-patient
#     - us-core-encounter
#     - us-core-condition-encounter-diagnosis
#     - us-core-condition-problems-health-concerns
#     - us-core-medicationrequest
#     - us-core-observation-lab
#     - us-core-allergyintolerance
#     - us-core-immunization
#     - us-core-diagnosticreport-lab
#
set -euo pipefail

POPULATION="${CLINOSIM_US_VAL_POPULATION:-100}"
SEED="${CLINOSIM_US_VAL_SEED:-42}"
END="${CLINOSIM_US_VAL_END:-2026-06-30}"

echo "validate_us.sh: US FHIR (US Core) profile validation bridge"
echo "  population=$POPULATION seed=$SEED end=$END"

# --------------------------------------------------------------------------- #
# Sanity: clinosim on PATH
if ! command -v clinosim >/dev/null 2>&1; then
    echo "validate_us.sh: clinosim CLI not on PATH — 'pip install -e .' first" >&2
    exit 2
fi

# --------------------------------------------------------------------------- #
# 作業一時ディレクトリ
TMP=$(mktemp -d -t clinosim-us-validate.XXXXXX)
cleanup() { rm -rf "$TMP"; }
trap cleanup EXIT

OUT="$TMP/out"
mkdir -p "$OUT"

# --------------------------------------------------------------------------- #
# 1. US コホート生成 (FHIR R4)
echo ""
echo "== Step 1: US cohort 生成 =="
clinosim generate \
    --country US \
    --population "$POPULATION" \
    --seed "$SEED" \
    --format fhir-r4 \
    --output "$OUT" \
    --end "$END"

# --------------------------------------------------------------------------- #
# 2. US Core profile 対応 resource から代表サンプルを抽出
echo ""
echo "== Step 2: 検証対象サンプル抽出 =="
SAMPLES="$TMP/samples"
mkdir -p "$SAMPLES"

python3 - "$OUT/fhir_r4" "$SAMPLES" << 'PYEOF'
import json, sys
from pathlib import Path

fhir_dir = Path(sys.argv[1])
sample_dir = Path(sys.argv[2])

# Pick one representative resource per US Core profile bucket.
# Condition uses two profiles keyed by category:
#   - us-core-condition-encounter-diagnosis (category="encounter-diagnosis")
#   - us-core-condition-problems-health-concerns (category="problem-list-item")
targets = {
    "Patient": lambda r: True,
    "Encounter": lambda r: True,
    "MedicationRequest": lambda r: True,
    "AllergyIntolerance": lambda r: True,
    "Immunization": lambda r: True,
    # Lab Observation: category.coding.code == "laboratory"
    "Observation": lambda r: any(
        cc.get("code") == "laboratory"
        for cat in r.get("category", []) or []
        for cc in cat.get("coding", []) or []
    ),
    # Lab DiagnosticReport: category.coding.code == "LAB"
    "DiagnosticReport": lambda r: any(
        cc.get("code") == "LAB"
        for cat in r.get("category", []) or []
        for cc in cat.get("coding", []) or []
    ),
}
picked: dict[str, dict] = {}

# Condition split by category
condition_targets = {
    "encounter-diagnosis": "EncounterDiagnosis",
    "problem-list-item": "ProblemListItem",
}
condition_picked: dict[str, dict] = {}

for ndjson_path in sorted(fhir_dir.rglob("*.ndjson")):
    rt = ndjson_path.stem
    if rt == "Condition":
        with open(ndjson_path) as f:
            for line in f:
                r = json.loads(line)
                for cat in r.get("category", []) or []:
                    for cc in cat.get("coding", []) or []:
                        code = cc.get("code", "")
                        if code in condition_targets and code not in condition_picked:
                            condition_picked[code] = r
                            break
        continue
    if rt not in targets:
        continue
    if rt in picked:
        continue
    with open(ndjson_path) as f:
        for line in f:
            r = json.loads(line)
            if targets[rt](r):
                picked[rt] = r
                break

for rt, r in picked.items():
    (sample_dir / f"{rt}.json").write_text(
        json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8"
    )
for code, r in condition_picked.items():
    label = condition_targets[code]
    (sample_dir / f"Condition_{label}.json").write_text(
        json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8"
    )

expected_count = len(picked) + len(condition_picked)
print(f"  抽出済: {expected_count} 種 ({sorted(picked.keys()) + sorted(condition_picked.keys())})")
if not expected_count:
    print("  警告: 抽出対象 0 件。cohort が小さすぎる可能性あり", file=sys.stderr)
PYEOF

SAMPLE_COUNT=$(find "$SAMPLES" -name "*.json" | wc -l | tr -d ' ')
echo "  サンプルディレクトリ: $SAMPLES ($SAMPLE_COUNT files)"

# --------------------------------------------------------------------------- #
# 3. Validator 実行 (VALIDATOR_JAR 指定時のみ)
echo ""
echo "== Step 3: HL7 FHIR Validator 実行 =="
if [ -z "${VALIDATOR_JAR:-}" ]; then
    cat << 'MSG'
  VALIDATOR_JAR が未設定のため、実行を skip します。
  以下の手順で手動検証してください:

    1. Java 11+ をインストール
    2. clinosim terminology fetch --country us --with-validation
       (validator_cli.jar と US Core package を SHA256 検証して取得)
    3. clinosim terminology validator --country us --jar  (jar のパス)
       clinosim terminology validator --country us --home DIR
       (DIR/.fhir/packages に US Core を配置し、`ig` 行の <id>#<version> を -ig に渡す)
    4. 例 (US Core 9.0.0):
       java -Duser.home=DIR -jar validator_cli.jar \
         -version 4.0.1 \
         $(clinosim terminology validator --country us --args) \
         -ig hl7.fhir.us.core#9.0.0 \
         -profile http://hl7.org/fhir/us/core/StructureDefinition/us-core-patient \
         Samples/Patient.json
    5. スクリプト再実行時に VALIDATOR_JAR=... を設定すれば自動 dispatch:
       VALIDATOR_JAR=/path/to/validator_cli.jar ./scripts/validate_us.sh
MSG
    echo ""
    echo "validate_us.sh: サンプル抽出まで完了 (VALIDATOR_JAR 未設定のため validation skip)"
    exit 0
fi

if ! command -v java >/dev/null 2>&1; then
    echo "validate_us.sh: Java コマンドが見つかりません (Java 11+ が必要)" >&2
    exit 2
fi

if [ ! -f "$VALIDATOR_JAR" ]; then
    echo "validate_us.sh: VALIDATOR_JAR=$VALIDATOR_JAR が存在しません" >&2
    exit 2
fi

# --------------------------------------------------------------------------- #
# 3a. IG packages (Issue #4815)
#
# The US Core package and its URL, version and SHA256 are in the manifest
# (clinosim/codes/sources.yaml); `clinosim terminology fetch --country us
# --with-validation` downloads and verifies it, and `clinosim terminology
# validator --country us --home DIR` copies it into the validator's package
# cache (DIR/.fhir/packages), which the validator reads. A package the cache
# does not hold fails here (no online fallback), so a run never validates
# against an unpinned IG.
#
# STRICT=1: a run that validated no sample fails.
STRICT="${CLINOSIM_US_VAL_STRICT:-0}"

# The validator's package cache is <user.home>/.fhir/packages.
# CLINOSIM_US_VAL_HOME moves it (a local run can keep it out of $HOME).
VAL_HOME="${CLINOSIM_US_VAL_HOME:-$HOME}"
mkdir -p "$VAL_HOME/.fhir/packages"

IG_ARGS=()
echo ""
echo "== Step 3a: IG package install =="
if ! PKG_LINES=$(clinosim terminology validator --country us --home "$VAL_HOME"); then
    echo "validate_us.sh: the validation packages are not in the terminology cache" >&2
    echo "  run: clinosim terminology fetch --country us --with-validation" >&2
    exit 2
fi
while IFS=$'\t' read -r _kind _source _name; do
    [ -n "$_name" ] || continue
    echo "  $_kind: $_source -> $_name"
    if [ "$_kind" = "ig" ]; then
        IG_ARGS+=("-ig" "$_name")
    fi
done <<< "$PKG_LINES"

# Extra validator flags of the country (-locale, -sct ...): the manifest holds them,
# `clinosim terminology validator --args` prints them one per line.
VALIDATOR_ARGS=()
while IFS= read -r _flag; do
    [ -n "$_flag" ] && VALIDATOR_ARGS+=("$_flag")
done < <(clinosim terminology validator --country us --args)

# 各サンプルを検証 (profile URL は US Core IG の canonical URL を使用)
# (a function rather than an associative array, so the script also runs
# under the bash 3.2 that macOS ships)
_profile_for() {
    case "$1" in
        Patient.json) echo "http://hl7.org/fhir/us/core/StructureDefinition/us-core-patient" ;;
        Encounter.json) echo "http://hl7.org/fhir/us/core/StructureDefinition/us-core-encounter" ;;
        Condition_EncounterDiagnosis.json) echo "http://hl7.org/fhir/us/core/StructureDefinition/us-core-condition-encounter-diagnosis" ;;
        Condition_ProblemListItem.json) echo "http://hl7.org/fhir/us/core/StructureDefinition/us-core-condition-problems-health-concerns" ;;
        MedicationRequest.json) echo "http://hl7.org/fhir/us/core/StructureDefinition/us-core-medicationrequest" ;;
        Observation.json) echo "http://hl7.org/fhir/us/core/StructureDefinition/us-core-observation-lab" ;;
        AllergyIntolerance.json) echo "http://hl7.org/fhir/us/core/StructureDefinition/us-core-allergyintolerance" ;;
        Immunization.json) echo "http://hl7.org/fhir/us/core/StructureDefinition/us-core-immunization" ;;
        DiagnosticReport.json) echo "http://hl7.org/fhir/us/core/StructureDefinition/us-core-diagnosticreport-lab" ;;
        *) echo "" ;;
    esac
}

TOTAL=0
PASSED=0
FAILED=0
for sample in "$SAMPLES"/*.json; do
    filename=$(basename "$sample")
    profile=$(_profile_for "$filename")
    if [ -z "$profile" ]; then
        continue
    fi
    TOTAL=$((TOTAL + 1))
    echo "  validating $filename against $profile"
    if java -Duser.home="$VAL_HOME" -jar "$VALIDATOR_JAR" \
            -version 4.0.1 \
            ${VALIDATOR_ARGS[@]+"${VALIDATOR_ARGS[@]}"} \
            ${IG_ARGS[@]+"${IG_ARGS[@]}"} \
            -profile "$profile" \
            "$sample" >"$TMP/val_${filename}.log" 2>&1; then
        PASSED=$((PASSED + 1))
        echo "    PASS"
    else
        FAILED=$((FAILED + 1))
        echo "    FAIL — see $TMP/val_${filename}.log"
        # Every error the validator reports (the log is deleted on exit).
        grep -E "^ +(Error|Fatal) @" "$TMP/val_${filename}.log" | sed 's/^ */      /' || true
        tail -3 "$TMP/val_${filename}.log" | sed 's/^/      /'
    fi
done

echo ""
echo "== Summary =="
echo "  total=$TOTAL passed=$PASSED failed=$FAILED"
if [ "$FAILED" -gt 0 ]; then
    echo "validate_us.sh: FAIL — $FAILED / $TOTAL profile checks failed"
    exit 1
fi
if [ "$TOTAL" -eq 0 ]; then
    # STRICT モードでサンプル 0 は silent-no-op として fail
    echo "validate_us.sh: no samples validated (extraction may be broken)" >&2
    [ "$STRICT" = "1" ] && exit 1
fi
echo "validate_us.sh: PASS — all $TOTAL profile checks passed"
