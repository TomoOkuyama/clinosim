#!/usr/bin/env bash
#
# validate_jp.sh — JP FHIR プロファイル適合性検証ブリッジ(session 47 PR3 sub-PR-C)
#
# 目的:
#   clinosim の JP 出力(FHIR R4 NDJSON)を HL7 公式 FHIR Validator と
#   JP Core / JP-CLINS / JP-eCheckup IG に対して検証する。
#
# 使い方:
#   # 単純実行(validator jar 環境変数指定不要、自動 skip):
#   ./scripts/validate_jp.sh
#
#   # 実際に validator を回す(推奨。jar と IG は manifest の pin で取得、Issue #4815):
#   clinosim terminology fetch --country jp --with-validation
#   VALIDATOR_JAR=$(clinosim terminology validator --country jp --jar) ./scripts/validate_jp.sh
#
# 環境変数:
#   VALIDATOR_JAR              HL7 公式 validator jar のパス。未設定なら
#                              サンプル生成 + 検証手順出力のみ(skip)。
#   CLINOSIM_JP_VAL_POPULATION 生成 population(default 10)
#   CLINOSIM_JP_VAL_SEED       乱数 seed(default 42)
#   CLINOSIM_JP_VAL_END        snapshot date(default 2026-06-30)
#   CLINOSIM_JP_VAL_HEALTH     "1" のとき health_checkup opt-in module を有効化
#
# validator jar と JP IG パッケージ(JP Core / JP-CLINS / jpfhir-terminology /
# JP-eCheckup)の URL・version・SHA256 は clinosim/codes/sources.yaml が唯一の
# 出所。`clinosim terminology fetch --country jp --with-validation` が検証して
# 取得する(Java 11+ が必要なのは validator の実行だけ)。
#
# 検証範囲(MVP):
#   - JP Core Bundle 生成後、以下の profile 対象 resource 各 1 件を抽出:
#     JP_Condition_eCS / JP_AllergyIntolerance_eCS /
#     JP_Observation_LabResult_eCS / JP_MedicationRequest_eCS /
#     JP_Procedure_eCS / JP_Composition_eDischargeSummary /
#     JP_Composition_eReferral / JP_Composition_eCheckupGeneral(opt-in 時)
#   - 各サンプルに対して validator を実行、結果を集約。
#   将来 sub-PR で:全 resource 検証 / CI 自動 fail gate / 実 IG package
#   URL 更新への追従を追加可能。
#
set -euo pipefail

POPULATION="${CLINOSIM_JP_VAL_POPULATION:-10}"
SEED="${CLINOSIM_JP_VAL_SEED:-42}"
END="${CLINOSIM_JP_VAL_END:-2026-06-30}"
HEALTH="${CLINOSIM_JP_VAL_HEALTH:-1}"

echo "validate_jp.sh: JP FHIR profile validation bridge"
echo "  population=$POPULATION seed=$SEED end=$END health_checkup=$HEALTH"

# --------------------------------------------------------------------------- #
# Sanity: clinosim on PATH
if ! command -v clinosim >/dev/null 2>&1; then
    echo "validate_jp.sh: clinosim CLI not on PATH — 'pip install -e .' first" >&2
    exit 2
fi

# --------------------------------------------------------------------------- #
# 作業一時ディレクトリ
TMP=$(mktemp -d -t clinosim-jp-validate.XXXXXX)
cleanup() { rm -rf "$TMP"; }
trap cleanup EXIT

OUT="$TMP/out"
mkdir -p "$OUT"

# --------------------------------------------------------------------------- #
# 1. JP コホート生成(FHIR R4)
echo ""
echo "== Step 1: JP cohort 生成 =="
GEN_ARGS=(
    generate
    --country JP
    --population "$POPULATION"
    --seed "$SEED"
    --format fhir-r4
    --output "$OUT"
    --end "$END"
)
if [ "$HEALTH" = "1" ]; then
    # health_checkup opt-in を有効化するために --enable-module 相当の CLI が
    # 現状無いため、SimulatorConfig 直接指定は Python 経由で行う。将来
    # sub-PR で CLI --enable-module <name> を追加すれば簡潔になる。
    echo "  health_checkup opt-in を Python 経由で有効化"
    python3 - "$OUT" "$POPULATION" "$SEED" "$END" << 'PYEOF'
import sys, tempfile
from pathlib import Path
from clinosim.simulator.engine import run_beta
from clinosim.types.config import SimulatorConfig
from clinosim.modules.output.cif_writer import write_cif
from clinosim.modules.output.fhir_r4.builder import convert_cif_to_fhir
from clinosim.modules.document.narrative.passes import TemplateNarrativePass

out_dir, pop, seed, end = sys.argv[1:]
cfg = SimulatorConfig(
    country="JP", random_seed=int(seed),
    catchment_population=int(pop),
    snapshot_date=end,
    modules={"health_checkup": True},
)
dataset = run_beta(cfg)
out = Path(out_dir)
cif_dir = out / "cif"
fhir_dir = out / "fhir_r4"
write_cif(dataset, str(cif_dir))
TemplateNarrativePass(cif_dir=str(cif_dir), country="JP").run()
convert_cif_to_fhir(str(cif_dir), str(fhir_dir), country="JP")
print(f"  generated: {len(dataset.patients)} records into {out}")
PYEOF
else
    clinosim "${GEN_ARGS[@]}"
fi

# --------------------------------------------------------------------------- #
# 2. JP profile 対応 resource から代表サンプルを抽出
echo ""
echo "== Step 2: 検証対象サンプル抽出 =="
SAMPLES="$TMP/samples"
mkdir -p "$SAMPLES"

# jq 使用可否
if ! command -v jq >/dev/null 2>&1; then
    echo "validate_jp.sh: jq が見つからないため Python で抽出" >&2
fi

python3 - "$OUT/fhir_r4" "$SAMPLES" << 'PYEOF'
import json, sys
from pathlib import Path

fhir_dir = Path(sys.argv[1])
sample_dir = Path(sys.argv[2])

# 各 JP profile 対応 resource type から代表 1 件を抽出。
# Composition は type.coding.code で内訳を分けて 3 種すべて拾う。
picked: dict[str, dict] = {}
targets = {
    "Condition": lambda r: True,
    # Only a record that declares JP_AllergyIntolerance_eCS: the No Known
    # Allergies record has no JFAGY code and stays on JP Core by design
    # (Issue #3128), so validating it against eCS reports a false failure.
    "AllergyIntolerance": lambda r: "http://jpfhir.jp/fhir/eCS/StructureDefinition/JP_AllergyIntolerance_eCS"
    in ((r.get("meta") or {}).get("profile") or []),
    # Only a laboratory Observation that declares JP_Observation_LabResult_eCS: a
    # laboratory result without a JLAC code stays on JP Core by design, so
    # validating it against eCS (which requires a specimen) reports a false failure.
    "Observation": lambda r: any(
        cc.get("code") == "laboratory"
        for cat in r.get("category", []) or []
        for cc in cat.get("coding", []) or []
    )
    and "http://jpfhir.jp/fhir/eCS/StructureDefinition/JP_Observation_LabResult_eCS"
    in ((r.get("meta") or {}).get("profile") or []),
    "MedicationRequest": lambda r: True,
    "Procedure": lambda r: True,
}
composition_targets = {"18842-5", "57133-1", "53576-5"}
composition_picked: dict[str, dict] = {}

for ndjson_path in sorted(fhir_dir.rglob("*.ndjson")):
    rt = ndjson_path.stem
    if rt == "Composition":
        with open(ndjson_path) as f:
            for line in f:
                r = json.loads(line)
                for cc in r.get("type", {}).get("coding", []):
                    code = cc.get("code", "")
                    if code in composition_targets and code not in composition_picked:
                        composition_picked[code] = r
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

# 書き出し
for rt, r in picked.items():
    (sample_dir / f"{rt}.json").write_text(
        json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8"
    )
for code, r in composition_picked.items():
    label = {
        "18842-5": "DischargeSummary",
        "57133-1": "ReferralNote",
        "53576-5": "HealthCheckupReport",
    }.get(code, code)
    (sample_dir / f"Composition_{label}.json").write_text(
        json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8"
    )

expected_count = len(picked) + len(composition_picked)
print(f"  抽出済: {expected_count} 種 ({sorted(picked.keys()) + sorted(composition_picked.keys())})")
if not expected_count:
    print("  警告: 抽出対象 0 件。cohort が小さすぎる可能性あり", file=sys.stderr)
PYEOF

# Issue #3147: a document Composition is validated inside its document
# Bundle (the Composition and every resource it references), so the
# validator can resolve the referenced resources' profiles for the entry
# slices. Other samples stay standalone.
for comp in "$SAMPLES"/Composition_*.json; do
    [ -e "$comp" ] || continue
    echo "  $(basename "$comp"):"
    python3 "$(dirname "$0")/fhir_document_bundle.py" "$OUT/fhir_r4" "$comp" "$comp"
done

SAMPLE_COUNT=$(find "$SAMPLES" -name "*.json" | wc -l | tr -d ' ')
echo "  サンプルディレクトリ: $SAMPLES ($SAMPLE_COUNT files)"

# --------------------------------------------------------------------------- #
# 3. Validator 実行(VALIDATOR_JAR 指定時のみ)
echo ""
echo "== Step 3: HL7 FHIR Validator 実行 =="
if [ -z "${VALIDATOR_JAR:-}" ]; then
    cat << 'MSG'
  VALIDATOR_JAR が未設定のため、実行を skip します。
  以下の手順で検証してください:

    1. Java 11+ をインストール
    2. clinosim terminology fetch --country jp --with-validation
       (validator_cli.jar と JP IG パッケージを SHA256 検証して取得)
    3. VALIDATOR_JAR=$(clinosim terminology validator --country jp --jar) \
         ./scripts/validate_jp.sh
       (パッケージは validator の package cache に配置され、IG は
        `-ig <id>#<version>` で渡される)
MSG
    echo ""
    echo "validate_jp.sh: サンプル抽出まで完了(VALIDATOR_JAR 未設定のため validation skip)"
    exit 0
fi

if ! command -v java >/dev/null 2>&1; then
    echo "validate_jp.sh: Java コマンドが見つかりません(Java 11+ が必要)" >&2
    exit 2
fi

if [ ! -f "$VALIDATOR_JAR" ]; then
    echo "validate_jp.sh: VALIDATOR_JAR=$VALIDATOR_JAR が存在しません" >&2
    exit 2
fi

# --------------------------------------------------------------------------- #
# 3a. IG packages (Issue #4815)
#
# The JP packages and their URLs, versions and SHA256 are in the manifest
# (clinosim/codes/sources.yaml); `clinosim terminology fetch --country jp
# --with-validation` downloads and verifies them, and `clinosim terminology
# validator --country jp --home DIR` copies them into the validator's package
# cache (DIR/.fhir/packages), where the validator resolves them. A dependency
# that no package registry serves under the id#version an IG declares
# (jpfhir-terminology.r4#2.0.0, jp-core.r4#1.1.2-clins) is installed under that
# name (the manifest's alias_id / alias_version). A LOINC CodeSystem
# is dropped from the copies (Issue #4735: tx.fhir.org refuses LOINC sent by the
# validator as a tx-resource and holds the full LOINC itself).
#
# STRICT=1: a run that validated no sample fails.
STRICT="${CLINOSIM_JP_VAL_STRICT:-0}"

# The validator's package cache is <user.home>/.fhir/packages.
# CLINOSIM_JP_VAL_HOME moves it (a local run can keep it out of $HOME).
VAL_HOME="${CLINOSIM_JP_VAL_HOME:-$HOME}"
mkdir -p "$VAL_HOME/.fhir/packages"

IG_NAMES=()
CLINS_IG=""
echo ""
echo "== Step 3a: IG package install =="
if ! PKG_LINES=$(clinosim terminology validator --country jp --home "$VAL_HOME"); then
    echo "validate_jp.sh: the validation packages are not in the terminology cache" >&2
    echo "  run: clinosim terminology fetch --country jp --with-validation" >&2
    exit 2
fi
while IFS=$'\t' read -r _kind _source _name; do
    [ -n "$_name" ] || continue
    echo "  $_kind: $_source -> $_name"
    if [ "$_kind" = "ig" ]; then
        # Passed to the validator as a .tgz path, not as `<id>#<version>`:
        # validator_cli 7.0.9 does not resolve an IG installed in its package cache
        # by that name (it ends in "Unable to find/resolve/read -ig ...", a Java
        # exception, on every run), and the IG's folder given as a path loads
        # without its dependencies (JP Core, the HL7 extensions package). A .tgz
        # path loads the IG and installs its dependencies. The tgz is packed from
        # the folder the install step above put in the package cache.
        _tgz="$TMP/ig/${_source}.tgz"
        mkdir -p "$TMP/ig"
        tar -czf "$_tgz" -C "$VAL_HOME/.fhir/packages/$_name" package
        IG_NAMES+=("$_tgz")
        [ "$_source" = "jp-clins" ] && CLINS_IG="$_tgz"
    fi
done <<< "$PKG_LINES"

# Extra validator flags of the country (-locale, -sct ...): the manifest holds them,
# `clinosim terminology validator --args` prints them one per line.
VALIDATOR_ARGS=()
while IFS= read -r _flag; do
    [ -n "$_flag" ] && VALIDATOR_ARGS+=("$_flag")
done < <(clinosim terminology validator --country jp --args)

# 各サンプルを検証(profile URL は JP FHIR IG の canonical URL を使用)
# (a function rather than an associative array, so the script also runs
# under the bash 3.2 that macOS ships)
_profile_for() {
    case "$1" in
        Condition.json) echo "http://jpfhir.jp/fhir/eCS/StructureDefinition/JP_Condition_eCS" ;;
        AllergyIntolerance.json) echo "http://jpfhir.jp/fhir/eCS/StructureDefinition/JP_AllergyIntolerance_eCS" ;;
        Observation.json) echo "http://jpfhir.jp/fhir/eCS/StructureDefinition/JP_Observation_LabResult_eCS" ;;
        MedicationRequest.json) echo "http://jpfhir.jp/fhir/eCS/StructureDefinition/JP_MedicationRequest_eCS" ;;
        Procedure.json) echo "http://jpfhir.jp/fhir/eCS/StructureDefinition/JP_Procedure_eCS" ;;
        Composition_DischargeSummary.json) echo "http://jpfhir.jp/fhir/eDischargeSummary/StructureDefinition/JP_Composition_eDischargeSummary" ;;
        Composition_ReferralNote.json) echo "http://jpfhir.jp/fhir/eReferral/StructureDefinition/JP_Composition_eReferral" ;;
        Composition_HealthCheckupReport.json) echo "http://jpfhir.jp/fhir/eCheckup/StructureDefinition/JP_Composition_eCheckupGeneral" ;;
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
    PROFILE_ARGS=(-profile "$profile")
    case "$filename" in
        Composition_*)
            # A document Bundle: the Composition is validated against the
            # profile its meta.profile declares, which must be $profile.
            if ! python3 -c 'import json,sys; sys.path.insert(0, sys.argv[1]); from fhir_document_bundle import declares_profile; sys.exit(0 if declares_profile(json.load(open(sys.argv[2])), sys.argv[3]) else 1)' \
                    "$(dirname "$0")" "$sample" "$profile"; then
                FAILED=$((FAILED + 1))
                echo "  $filename: the Composition does not declare $profile — FAIL"
                continue
            fi
            PROFILE_ARGS=()
            echo "  validating $filename (document Bundle) against $profile" ;;
        *)
            echo "  validating $filename against $profile" ;;
    esac
    # The JP-eCheckup and JP-CLINS packages both define the CodeSystem
    # http://jpfhir.jp/fhir/Common/CodeSystem/doc-typecodes: JP-eCheckup
    # 1.7.0 as version 1.0.0 with 53576-5 (the code its
    # JP_Composition_eCheckupGeneral fixes), JP-CLINS 1.13.0 as version 5.11
    # without it. The validator takes the later version, so a health-checkup
    # report is validated without the JP-CLINS package.
    SAMPLE_IG_ARGS=()
    for _name in ${IG_NAMES[@]+"${IG_NAMES[@]}"}; do
        if [ "$filename" = "Composition_HealthCheckupReport.json" ] && [ "$_name" = "$CLINS_IG" ]; then
            continue
        fi
        SAMPLE_IG_ARGS+=("-ig" "$_name")
    done
    # The validator keeps a terminology cache in its Java temp directory
    # (default-tx-cache) that is keyed by request, not by package version; a
    # verdict cached from an earlier run (for example with another
    # jpfhir-terminology) is then replayed. A temp directory of its own per run
    # keeps every verdict fresh (Issue #4920).
    mkdir -p "$TMP/jtmp"
    if java -Djava.io.tmpdir="$TMP/jtmp" -Duser.home="$VAL_HOME" -jar "$VALIDATOR_JAR" \
            -version 4.0.1 \
            ${VALIDATOR_ARGS[@]+"${VALIDATOR_ARGS[@]}"} \
            ${SAMPLE_IG_ARGS[@]+"${SAMPLE_IG_ARGS[@]}"} \
            ${PROFILE_ARGS[@]+"${PROFILE_ARGS[@]}"} \
            "$sample" >"$TMP/val_${filename}.log" 2>&1; then
        PASSED=$((PASSED + 1))
        echo "    PASS"
    else
        FAILED=$((FAILED + 1))
        echo "    FAIL — see $TMP/val_${filename}.log"
        # Every error the validator reports (the log is deleted on exit).
        grep -E "^ +(Error|Fatal) @" "$TMP/val_${filename}.log" | sed 's/^ */      /' || true
        # A crash of the validator itself (a Java exception) is told by its first
        # lines; the tail of a stack trace alone does not name the cause.
        if grep -q -E "^(Exception in thread|java\.|org\.[a-z.]+\.[A-Za-z]*(Exception|Error))|^Caused by:" "$TMP/val_${filename}.log"; then
            echo "      validator crashed; first lines of the log:"
            head -20 "$TMP/val_${filename}.log" | sed 's/^/      | /'
        fi
        tail -3 "$TMP/val_${filename}.log" | sed 's/^/      /'
    fi
done

echo ""
echo "== Summary =="
echo "  total=$TOTAL passed=$PASSED failed=$FAILED"
if [ "$FAILED" -gt 0 ]; then
    echo "validate_jp.sh: FAIL — $FAILED / $TOTAL profile checks failed"
    exit 1
fi
if [ "$TOTAL" -eq 0 ]; then
    # STRICT モードでサンプル 0 は silent-no-op として fail(sub-PR-C 高度化)
    echo "validate_jp.sh: no samples validated (extraction may be broken)" >&2
    [ "$STRICT" = "1" ] && exit 1
fi
echo "validate_jp.sh: PASS — all $TOTAL profile checks passed"
