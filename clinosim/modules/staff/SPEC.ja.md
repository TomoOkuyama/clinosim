# staff — 医療スタッフの生成と割り当て

## 目的
病院のスタッフ名簿 (医師、看護師、臨床検査技師、放射線科医、薬剤師、コメディカル。それぞれ氏名、性別、資格取得年、診療科、勤務先電話、メールを持つ) を実行ごとに 1 回生成し、臨床イベントに名簿のメンバーを割り当てる。これにより、記録に「誰が行ったか」がもっともらしく残り、スタッフへの参照がすべて名簿のメンバーに解決される。名簿は FHIR の `Practitioner` と `PractitionerRole` リソースになる。

## 入力
- `generate_roster` には `hospital_scale` (`str`)、`country` (`"JP"` または `"US"`)、numpy の `Generator`。
- `hospital_config` (検証済みの病院コンフィグの dict。[`facility`](../facility/SPEC.ja.md) を参照): `available_departments`、`wards`、`departments_without_physicians`、`resource_capacity.inpatient_beds`、`resource_capacity.operating_rooms`。渡さない場合、名簿は診療科 1 つ (`internal_medicine`)・病棟看護師なしで、`DEFAULT_INPATIENT_BEDS` (50) 床の規模になる。
- ロケールの氏名プール (`clinosim/locale/<cc>/names.yaml`) と、スタッフの勤務先電話のパターン (`addresses.yaml`)。

## 出力
- `StaffRoster` (`clinosim/types/staff.py`): `StaffMember` のリスト。`get_by_role(role, department="")` と `get_by_id(staff_id)` を持つ。`StaffMember` のフィールドは `staff_id`、`name`、`role`、`department`、`specialty`、`qualification_year`、`sex`、`phone`、`email`、`ward` (看護師)、`name_phonetic` (JP の氏名のカナ読み。US は空)。
- `assign_staff(...)`: イベント内の役割から `staff_id` への dict。

## 依存
- `facility` が作る病院コンフィグ (dict として) と、国のロケールの氏名データを読む。生成のために他の `clinosim.modules.*` を import しない。

## 内部設計

コードはすべて `clinosim/modules/staff/engine.py` にあり、人数・除数・範囲はすべて `_staff_thresholds.py` の名前付き定数である。名簿は実行の初めに専用の乱数ストリーム (キー `roster` のフェーズ用ジェネレータ) から 1 回生成され、以後は参照されるだけで、シミュレーション期間中に変化しない。

## 確定仕様

### 1. 名簿の生成 (`generate_roster`)

医師と看護師のスタッフ ID は `<接頭辞>-<診療科コード>-<n>` (`DR-IM-001`、`NS-IM-001`。診療科コードは `engine.py` の表にある 2 文字のコード、なければ診療科 ID の先頭 2 文字の大文字)。その他は固定の形式である。生成順は固定で、診療科を足しても先に生成したスタッフは変わらない。

`available_departments` の診療科ごとの医師数 (`departments_without_physicians` の診療科には医師を置かない。既定は栄養管理科、医療社会事業科、放射線科、健診):

| 診療科 | 人数 |
|---|---|
| `internal_medicine` | `max(4, inpatient_beds // 8)` |
| `general_surgery` | `max(2, inpatient_beds // 50)` |
| `emergency_medicine` | `max(3, inpatient_beds // 12)` |
| `nephrology`、`endocrinology` | 1 |
| `cardiology`、`pulmonology`、`gastroenterology`、`neurology`、`orthopedics`、`neurosurgery`、`trauma_surgery`、`primary_care` | 2 |
| 上記以外の診療科 (リハビリテーション科、腫瘍内科、精神科、産婦人科など) | 2 |

産婦人科は、病棟の看護師とともに、ほかのすべての後に生成する。

看護師: `available_departments` の診療科の下にある病棟ごとに 1 つのプール。ただし救急とプライマリケアの診療科、および `ER` と `OPD` という名前の病棟は除く (外来の腫瘍内科の `OPD-ONC` は病棟として数える)。病棟あたりの病床は `max(6, inpatient_beds // 病棟数)` (該当する病棟がなければ 10)、各病棟の看護師は `max(6, 病棟あたりの病床 // 2 + 3)` 名。産婦人科の病棟 (産科病棟と新生児室) は病棟数に数えず、病棟あたり同じ人数の看護師を最後に生成する。救急とプライマリケアには、最初の病棟に看護師を 5 名ずつ置く。看護師の ID は診療科内で連番となり、`ward` は生成した病棟である。

規模に依存しない固定のスタッフ: 臨床検査技師 10 名 (`TECH-LAB-001`〜)、放射線科医 4 名 (`DR-RAD-001`〜)、薬剤師 8 名 (`PH-001`〜)、コメディカルの表 `EXTRA_STAFF_ROLES` の理学療法士 4、作業療法士 2、言語聴覚士 2、医療ソーシャルワーカー 2、管理栄養士 3 名。

麻酔科: `general_surgery`、`orthopedics`、`neurosurgery`、`trauma_surgery`、`obstetrics_gynecology` のいずれかがあれば、名簿に麻酔科を加え、医師を `max(2, operating_rooms)` 名置く (`roster_departments` は設定された診療科に `anesthesiology` を加えて返す。FHIR の施設出力がこれを使い、各 Practitioner の診療科に Organization が対応するようにしている)。

属性: 医師の性別は確率 0.65 で男性、看護師は確率 0.85 で女性。臨床検査技師は女・男の交互、放射線科医は男・女の交互、薬剤師は女・男の交互。コメディカルは表の各行の女性比率で引く。資格取得年は一様分布で、医師 `[1985, 2020)`、看護師 `[1995, 2023)`、臨床検査技師と薬剤師 `[2000, 2023)`、放射線科医 `[1990, 2015)`、コメディカル `[2005, 2023)`。勤務先電話はその国の `addresses.yaml` のパターンから、メールは `<小文字の staff_id>@hospital.example.org`。氏名はロケールのプールから姓と名を引き、並び順と区切りは国プロファイルに従う。JP の氏名にはカナ読みも付く。プールが空のときは `Staff-<4 桁>`。

同梱の 3 病院の名簿の規模 (JP、人数は乱数シードによらない): small は医師 13、看護師 34 (全 82 名)、medium は医師 28、看護師 64 (全 127 名)、large は医師 72、看護師 164 (全 271 名)。

### 2. 割り当て (`assign_staff(event_type, department, roster, rng)`)

呼び出しごとに、該当するプールから一様に引き (`rng.choice`)、プールがある役割だけを返す。

| `event_type` | 返すキー | プール |
|---|---|---|
| `admission`、`rounds`、`discharge` | `attending_physician` | `department` の医師、なければ `department` の放射線科医、なければ `specialty` が `department` に等しいか含む医師、なければ麻酔科以外の任意の医師 |
| | `primary_nurse` | `department` の看護師、なければ任意の看護師 |
| `lab_collection`、`lab_result` | `performing_technician` | 任意の臨床検査技師 |
| `imaging_interpretation` | `interpreting_radiologist` | 任意の放射線科医 |
| `medication_administration` | `administering_nurse` | `department` の看護師 (診療科に看護師がいなければキーなし) |

ほかの event type は空の dict を返す。キーがないとき (名簿が空のテスト用データ、または看護師のいない診療科への `medication_administration`) には、呼び出し側が `FALLBACK_PHYSICIAN_ID` (`DR-001`)、`FALLBACK_NURSE_ID` (`NS-001`)、`FALLBACK_TECH_ID` (`TECH-001`) を使う。

モジュールにあるその他の選択関数:
- `select_surgical_team(roster, department, rng)` は `(surgeon_id, anesthesiologist_id)` を返す。術者は、診療科が外科系であればその診療科から、そうでなければ一般外科から、それもなければ麻酔科以外の任意の医師から選ぶ。麻酔科医は麻酔科から、なければ術者以外の医師から選ぶ。
- `scoped_nurses(roster, ward=, department=)` は、その病棟の看護師、なければその診療科の看護師、なければ全看護師を返す。
- `assign_ed_physician(roster, stay_id)` は、入院 (stay) ID の安定したハッシュで救急医を選ぶ。乱数ストリームを使わないので、救急医を名指しするすべての記録が同じ人に解決される。
- `assign_rehab_therapist(roster, therapy_type, encounter_id)` は、職種 (PT / OT / ST) のセラピストをエンカウンター ID の安定したハッシュで選ぶ。1 回の入院では職種ごとに同じセラピストになる。

入院では、主治医と担当看護師を 1 回だけ割り当て、その入院の以後の記録は同じ主治医を使う。モジュールは、選んだ人がイベントの時刻に勤務中かどうかを確かめない。

## 未実装

以前の草稿の仕様書は、存在しないスタッフのシミュレーションを記述していた。次のものはコードにない。

- `HospitalProfile` の入力、`StaffProfile`、`StaffAssignment`、`StaffLifecycleEvent`、`ShiftSchedule` の型。
- スタッフの資格・認定、サブスペシャルティ、専門領域、`active_period`、勤務パターン。スタッフが持つのは上に挙げたフィールドだけである。
- 看護師長、NP、フェロー、研修医、助産師、新生児科医、ケースマネージャーという職種。職種は `physician`、`nurse`、`lab_technician`、`radiologist`、`pharmacist`、`physical_therapist`、`occupational_therapist`、`speech_therapist`、`medical_social_worker`、`dietitian` である。
- シフト表、当直、週末・祝日の主治医の代替、4 月・7 月の交代による影響、勤務中であることを確かめる割り当て ([`facility`](../facility/SPEC.ja.md) の病院のシフト別人員水準は、待ち時間を変えるだけで、誰の名前が記録されるかは変えない)。
- 採用、退職、異動、休職、離職のイベント。
- 負荷分散やサブスペシャルティの一致による主治医の選択、継続して診る併診医の割り当て、ユニット別の看護師対患者比 (病棟あたりの看護師数は上の式)。
- 国別の職位階層 (教授・准教授など。Attending / Fellow / Resident)。

## 設計メモ
- スタッフは 1 回だけ生成する。入院の主治医は 1 回選んで入院中は変えないので、1 つのエンカウンターのノート、オーダー、退院サマリーの記載者が一貫する。
- 氏名、電話、メールは合成である。メールのドメインは予約された `example.org` を使う。
- 名簿はスタッフの身元の単一の情報源である。シミュレータ、看護の担当看護師の選択、投薬実施、FHIR の Practitioner 出力が、同じ `StaffRoster` を読む。
