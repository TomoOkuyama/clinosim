---
target: clinosim/simulator/README.md
section: "## Directory contents"
section_ja: "## ディレクトリ構成"
kind: paragraph
---

## en

A home medication the discharge withheld for renal function is a held medication too (Issue #4331): `helpers._note_held_medications` records each home medication at admission that the stay's safety-skip log holds for renal function (`_renal_withheld_home_medications`: the rule id `DISCHARGE_RENAL_WITHHOLD_RULE`, or the renal-impairment reason of the renal hold list) with the reason `renal` and the logged reason text, so the yearly profile leaves it out and no visit renews it. At a visit that renews prescriptions, `outpatient._restart_renal_holds` re-evaluates the discharge's renal rules with the visit's creatinine and renal function (`_renal_rule_at_visit`; the visit passes its lab results and state to `_renewal_prescription`) and restarts the drug only when no rule withholds it; a visit without a creatinine keeps the hold.

## ja

退院時に腎機能を理由に外した在宅薬も保留中の薬とする(Issue #4331)。`helpers._note_held_medications` は、入院時の在宅薬のうちその入院の安全スキップログが腎機能で保留したもの(`_renal_withheld_home_medications`: 規則 ID `DISCHARGE_RENAL_WITHHOLD_RULE`、または腎機能保留リストの腎機能低下の理由)を、理由 `renal` と記録された理由の文とともに記録する。年ごとのプロファイルはそれを除き、どの受診でも継続処方しない。処方を継続する受診では `outpatient._restart_renal_holds` が受診のクレアチニンと腎機能で退院時の腎機能の規則を改めて判断し(`_renal_rule_at_visit`。受診は検査結果と状態を `_renewal_prescription` に渡す)、どの規則も外さないときだけ再開する。クレアチニンのない受診では保留が続く。
