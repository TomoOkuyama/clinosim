---
target: clinosim/simulator/README.md
section: "## Directory contents"
section_ja: "## ディレクトリ構成"
kind: paragraph
---

## en

A home medication held at discharge for acute kidney injury restarts when a creatinine recheck shows recovery (Issue #4350): `helpers._note_held_medications` also records a home medication the AKI course held at discharge (`_aki_held_home_medications`, the reason `aki`) and gives each hold whose restart rule reads the renal recovery the patient's usual creatinine as its baseline, the stay's lowest creatinine only for a patient without a physiological profile (`_note_baseline_creatinine`, Issue #4433). `outpatient._renewal_prescription` re-evaluates the held medications at a visit that renews prescriptions and at the post-discharge visit (`post_discharge`, the recheck the discharge instruction announces); `_resume_held_medications` passes the visit's creatinine (`_visit_creatinine`, also read by `_renal_rule_at_visit`) to `disease.discharge_holds.resumption_due` and restarts a `renal_recovered` drug only when the discharge's renal rules do not withhold it at the visit. A post-discharge visit that restarts a drug renews the prescription (`held_medication.resumed.renal_recovered`, `held_medication.resume.renal_rule_withholds`, `held_medication.recorded.aki`).

## ja

急性腎障害のため退院時に保留した在宅薬は、クレアチニンの再検で回復が示されると再開する(Issue #4350)。`helpers._note_held_medications` は AKI 経過が退院時に保留した在宅薬も記録し(`_aki_held_home_medications`、理由 `aki`)、腎機能の回復を読む再開規則の保留には患者の平常時のクレアチニンを基準値として持たせる(生理プロファイルのない患者だけ入院中のクレアチニンの最低値、`_note_baseline_creatinine`、Issue #4433)。`outpatient._renewal_prescription` は処方を継続する受診と退院後受診(`post_discharge`、退院指導が告げる再検)で保留中の薬を改めて判断する。`_resume_held_medications` は受診のクレアチニン(`_visit_creatinine`。`_renal_rule_at_visit` も読む)を `disease.discharge_holds.resumption_due` に渡し、`renal_recovered` の薬は受診時に退院時の腎機能の規則が外さない場合だけ再開する。薬を再開した退院後受診は処方を継続する(`held_medication.resumed.renal_recovered`、`held_medication.resume.renal_rule_withholds`、`held_medication.recorded.aki`)。
