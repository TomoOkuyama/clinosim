---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 3. Snapshot at export"
section_ja: "## 3. 出力時のスナップショット"
kind: row
---

## en

| A record lists the home medications current at its own encounter, never a drug the patient first started later (Issue #4577). The per-year profiles of a person share one `PatientProfile`, whose `current_medications` the simulation keeps replacing (a discharge prescription, a statin titration, the yearly profile), and the records are written after the forward loop; so the CIF writer writes as each record's `patient.current_medications` the list its encounter began with (`medications_of_record`: the record's `home_medications_at_admission`, else the patient's list as of the start of the record's first encounter, `medications_on`), not the shared list at the end of the run. The post-records medication-monitoring enricher reads the same list, so a monitoring lab names only a drug the patient takes at that encounter. The simulator's live list is not changed. Draws nothing. | `modules/patient/medication_timeline.py` (`medications_of_record`, `with_medications`); `modules/output/cif_writer.py::cif_record_dict`; `modules/monitoring/enricher.py::_inject_for_record` | `tests/unit/test_record_medications_as_of_4577.py` |

## ja

| 記録には、その encounter の時点で服用中の常用薬を載せ、後から開始された薬は決して載せない(Issue #4577)。同じ人の年ごとの profile は 1 つの `PatientProfile` を共有し、その `current_medications` はシミュレーション中に置き換わり続ける(退院処方、スタチンの調整、年ごとの profile)。記録はフォワードループの後に書き出されるため、CIF writer は各記録の `patient.current_medications` として、実行終了時の共有リストではなく、その encounter 開始時のリストを書く(`medications_of_record`:記録の `home_medications_at_admission`、無ければ記録の最初の encounter 開始時点の患者の薬、`medications_on`)。記録作成後の服薬モニタリング enricher も同じリストを読むので、モニタリング検査が挙げる薬はその encounter で服用中の薬に限られる。シミュレータが使う現在のリストは変えない。乱数は引かない。 | `modules/patient/medication_timeline.py`(`medications_of_record`, `with_medications`);`modules/output/cif_writer.py::cif_record_dict`;`modules/monitoring/enricher.py::_inject_for_record` | `tests/unit/test_record_medications_as_of_4577.py` |
