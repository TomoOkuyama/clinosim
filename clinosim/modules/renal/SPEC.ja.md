# renal — 腎機能に基づく診療判断

## 目的
腎機能が入院中の診療に何をもたらすかを決める: 静注抗菌薬の用量と間隔、急性腎障害 (AKI) が続く間の保留薬と退院の延期、間欠的血液透析。これらの判断とその参照データを所有する。腎臓の状態は `physiology`、用量の算術は `order` が持つ (設計 `docs/superpowers/specs/2026-11-28-modular-hooks-design.md` 3.2 節)。

## 入力
- 入院中の `OrderResult` (クレアチニン・カリウム・総 CO2・乳酸) と `VitalSignRecord` (体温)。
- 用量判断には `Order`、患者 (年齢・性別・受診に記録された体重)、`RenalDoseContext` (結果と国)。
- 透析の実施には `PhysiologicalState`。

## 出力
- 書き換えた抗菌薬 `Order` (用量・単位・頻度・表示名・意図の注記・`renal_crcl_ml_per_minute`・`renal_dose_adjusted`)。
- `AkiCourse`、検査で発症日を確定した AKI 合併症、退院判定の真偽値と延長日数。
- 血液透析の実施 (`start_session` が `state.dialysis_clearance` を設定し、`decay_dialysis_clearance` で効果が薄れる)。
- 乱数は引かず、CIF へ直接は書かない。

## 依存
- `drug_safety.hyperkalemia` (カリウム治療閾値) と `population.encounter_anthropometry` (記録された体重)。どちらも遅延 import。
- `codes.drugs`、`countries`、`datafiles`、`locale`、`types`、`fired_counters`。
- `procedure.engine` (血液透析 1 回の Procedure)。

## 確定仕様

### 抗菌薬の腎機能別用量区分 (`renal_antibiotic_dose.py`)
- クレアチニンクリアランスは、入院時の満年齢 (`age_in_years`、Issue #4557。年齢の項の出典は読んでおらず、記録で年齢の規則を一つにするための選択)・受診に記録された体重・判断時刻までに結果が出た直近のクレアチニン (なければ入院中の最初の結果) による Cockcroft-Gault 推定値。未成年、またはクレアチニンか体重から出せないときは `None`。
- 載っている薬剤と国は、オーダーの初回投与時にオーダーごとに一度だけ区分を得る (記録済みのクリアランスを持つオーダーは再判断しない)。単回投与・経口・載っていない薬剤や国・クリアランスのない患者は書かれたままにする。区分によって書かれたオーダーより頻回にはならない。
- 区分は用量係数、1 日の絶対用量または 1 回 mg の用量、間隔を持つ。`first_dose_unchanged` は添付文書が維持用量の表と別に定める初回用量を保つ。値と添付文書の出典は `reference_data/renal_antibiotic_dosing.yaml`。
- 規則の `columns` は同じ添付文書の表の別の列。列の `reference_dose_mg` ちょうどで書いたオーダーはその列の区分、それ以外は規則自身の区分をとる (Issue #4063: 米国のピペラシリン・タゾバクタム 3.375 g と 4.5 g)。列は書かれた用量だけで選び、オーダーの適応では選ばない。
- Cockcroft-Gault の値は `clearance.py` の一つの式 (`cockcroft_gault`、Issue #4136) で、`renal_antibiotic_dosing.yaml` の係数と端を守る方針 (`guard=True`: 体重かクレアチニンが正でない、または年齢が `age_base` 以上なら `None`) で呼ぶ。
- 日次ループが出す抗菌薬は、オーダーを出した時点で決める (`apply_renal_dose_at_placement`、Issue #4179)。初回投与についての同じ判断を、それまでの入院中の検査結果から行うので、オーダーはどの処理が読むより前に実際に投与する用法を記す。どのオーダー発行箇所もこのように決める (入院時オーダー、合併症の抗菌薬、原因不明の病態の入院は `order.renal_placement.decide_renal_dose_at_placement` を通す)。MAR は用量を決めない。
- オーダーを出す時点の判断は、その時点で分かっているものだけを読む (Issue #4179): オーダーの初回投与までに結果の出た最新のクレアチニン、無ければ `RenalDoseContext.home_creatinine` (患者の慢性期の基礎状態のクレアチニン、`physiology.engine.baseline_creatinine`)。初回投与より後に結果の出たクレアチニンは読まず、どちらも無ければオーダーは指示どおりのままにする。添付文書が初回量を固定する薬剤 (`first_dose_unchanged`) もオーダーを出す時点で決める。`apply_renal_dose_at_placement` はオーダーを決めたかどうかを返し、呼び出し側が指示どおりの初回量をオーダーに記録する (`Order.renal_first_dose`)。`apply_renal_dose` (初回投与までの最新の結果、無ければ入院中の最初の結果) は、入院の検査結果が出そろってから書くオーダー (院内感染の抗菌薬) のために残す。
- オーダーの初回投与より後に結果の出たクレアチニンは見直す (`review_renal_dose`、Issue #4316): そのような最新の結果からクリアランスを求め、書かれたとおりのオーダー (`Order.renal_written_regimen`。区分がオーダーを書き換えたときに記録する) を同じ区分で決め直す。実行中のオーダーと異なる用法 (どちら向きの区分の変化でも。回復したクリアランスでは書かれた用法に戻す) を返し、order モジュールが中止マーカーと置き換えオーダーとして書く (`order.renal_placement.renal_dose_changes`)。同じ用法になる結果では何も変えない。
- 見直しはクレアチニンの日々の変動で抗菌薬を区分の間で行き来させない (Issue #4421): 見直しで置き換えたオーダーは、置き換えから `review_stability.dwell_days` 以内には、新しいクリアランスが実行中のオーダーを決めたときのクリアランスから `review_stability.min_band_steps` 区分境界以上離れていない限り、再び置き換えない (`review_renal_dose(last_change_at=...)`、`renal.antibiotic_dose.review.dwell_held` で計数)。これは添付文書やガイドラインの規則ではなく clinosim のモデリング上の選択 (根拠とする出典は読んでいない) であり、YAML にもそう明記する。経口の投与見合わせとオーダーの最初の見直しは止めない。

### 経口の退院時区分 (`renal_antibiotic_dose.py`、Issue #4176)
- `renal_antibiotic_dosing.yaml` の `oral_bands` に載る薬剤 (エドキサバン 米国・日本、アカンプロサート 米国) の退院処方の項目は、退院時のクレアチニンクリアランスについて `oral_band_decision` で判断する。クリアランスは `creatinine_clearance` (退院時刻までに結果が出た直近のクレアチニン、入院時の年齢、受診に記録された体重、成人のみ) で求め、1 回の入院の入院中の用量と退院処方の項目は同じクリアランスを読む。
- 区分は、丸めたクリアランスが `max_crcl` を超えない最初のもので、添付文書の `interval_hours` での `dose_mg` を示す。適用される最も低い用量をとる: 区分の用量以下で書かれた項目 (体重によるエドキサバン減量など、別の規則ですでに下げた用量) や別の投与間隔で書かれた項目は用量を保ち、どの区分より高いクリアランスも同様。
- `withhold_max_crcl`: 丸めたクリアランスがこれ以下では添付文書が禁忌または推奨しないため、項目を処方から外し、退院時保留として記録する。区分と添付文書の引用は YAML にある。クリアランスを示さない添付文書の薬剤 (日本のアカンプロサート) は載せない。
- 退院時の規則は区分を持たず `withhold_max_crcl` だけでもよい (Issue #4285): 日本のアピキサバンとワルファリン。添付文書はクリアランス 15mL/min 未満または重篤な腎障害で禁忌とし、クリアランス別の用量を示さない。抗菌薬の規則と `withhold_max_crcl` のない規則は少なくとも 1 つの区分を示す。規則は継続する持参薬を含むすべての退院処方の項目に適用する。米国のアピキサバンとワルファリンは載せない (添付文書が腎機能による投与中止を示さない)。
- `vte_withhold_max_crcl` (Issue #4285): 項目が静脈血栓塞栓症 (深部静脈血栓症または肺血栓塞栓症の治療・再発抑制) を対象とするときのより厳しい制限で、`withhold_max_crcl` に加えて適用する。`treats_venous_thromboembolism(patient, disease_id)` が判断する: 入院の疾患が `venous_thromboembolism.disease_ids` に載るか、患者が `venous_thromboembolism.icd_prefixes` のいずれかで始まる ICD-10 コードの慢性疾患を持つ場合。ほかの適応も持つ患者には、薬剤が両方を対象とするため厳しい方の制限を適用する。日本のアピキサバン (エリキュース錠 2.5 / 9.2.3) とリバーロキサバン (イグザレルト錠 2.13 / 9.2.2) はこの適応では 29 以下、それ以外では 14 以下で処方から外す (2.4 / 2.12)。米国のリバーロキサバン (XARELTO 2.1、8.6、DVT・PE で "Avoid Use") はこの適応でのみ 14 以下で外す。退院処方の項目 (`oral_band_decision(..., vte=...)`)、持参薬の入院時オーダー (`oral_renal_dose_at_placement(..., disease_id)`)、外来受診での保留薬の再開判断は同じ規則を読む。
- 同じ区分が、載っている薬剤の継続する持参薬の入院中のオーダーも決める (Issue #4319)。`oral_renal_dose_at_placement` (`order.renal_placement.decide_home_medication_renal_dose` から呼ぶ) は、オーダーを出す時点で初回投与について、それまでに結果が出たクレアチニン、無ければ患者の普段のクレアチニン (`apply_renal_dose_at_placement` と同じクレアチニンの選び方) から、`oral_band_decision` と同じ区分の関数を適用する。区分の用量が用量より低ければ区分の用量とし、クリアランスが `withhold_max_crcl` 以下なら投与を見合わせ、オーダーせずに `oral_withhold_reason` で記録する。これで 1 つの区分が薬剤に入院中と退院時で 1 つの腎機能による用量を与え、持参薬に新しい区分を加えるのはデータの変更 (添付文書を引用した `oral_bands` の項目) だけで済む。区分のある薬剤は `drug_safety` の `renal_medication_rules.yaml` に処置を持たない (1 つの薬剤に入院時の腎機能の規則は 1 つ)。
- そのようなオーダーの区分は入院中にも見直す (Issue #4422)。`review_renal_dose` は、経口の区分を持つ薬剤の実行中の経口オーダー (`has_renal_review_rule`) のうち、オーダー時に同じ区分の関数でクリアランスを記録したものを、入院中の最新のクレアチニン (どの時刻の結果でも。持参薬の入院時オーダーは普段のクレアチニンで決めたため) と、入院の疾患による静脈血栓塞栓症の基準で読む。クリアランスが基準以下なら投与見合わせ (`RenalDoseReview.withhold`、用法なし) を返し、order モジュールが理由 `renal_withhold` の中止マーカーとして書く。区分の用量が実行中のオーダーと異なれば、書かれたとおりのオーダー (`Order.renal_written_regimen`。持参薬の入院時オーダーを区分で下げたときに `written_renal_regimen` で記録する) から区分の用法を返し、回復したクリアランスでは書かれた用法に戻す。`renal.home_medication_dose.review` の下で数える。

### Cockcroft-Gault の式 (`clearance.py`)
- `cockcroft_gault(age_years, weight_kg, creatinine_mg_dl, sex, *, age_base, denominator, female_factor, guard)` は `(age_base - 年齢) x 体重 / (denominator x クレアチニン)` で、性別が "F" で始まる (大文字小文字を問わない) ときは `female_factor` を掛ける。この順に計算するので、共通化しても各呼び出し側の浮動小数点の結果は変わらない。
- 係数と端の方針は呼び出し側が渡す。抗菌薬と抗凝固薬の用量 (`renal_antibiotic_dose.creatinine_clearance`) は `renal_antibiotic_dosing.yaml` の `cockcroft_gault` を `guard=True` で、VTE 予防 (`prophylaxis/engine.py`) は `prophylaxis_rules.yaml` の `creatinine_clearance` を `guard=False` で渡す (端を守らない: 体重の確認と正のクレアチニンだけを残す処理は呼び出し側が行い、年齢の項を超える年齢では負の値になる)。各呼び出し側が選ぶ年齢・体重・クレアチニンは呼び出し側のままで、その統一は後続の挙動を変える段階で行う。

### VTE 予防の用量の区間 (`dose_tiers.py`)
- `creatinine_series(record, unit)` は記録の `unit` のクレアチニン結果を古い順に返す (時刻・値がない結果と別の単位の結果は除く)。`dose_periods(series, *, start, end, crcl_of, crcl_below)` は各用量の区間がいつ始まるかを返す: `start` の区間は `start` 以前の直近の結果に従い、減量は一度だけ、その後の最初のクリアランスが `crcl_below` 未満の結果で行い、以後は減量のままとする。純関数で RNG なし。係数と閾値は呼び出し側 (`prophylaxis_rules.yaml`) のもの。`prophylaxis` から変更なしで移した (Issue #4200)。

### AKI 対応 (`aki_response.py`)
- 全てのクレアチニン結果に KDIGO 2012 の定義 (推奨 2.1.1) をかける。障害は、定義を満たした最初の結果から、障害開始後のピークから `recovery_fall_share` 低下した結果が出るまで継続とみなす。
- 直近のクレアチニンが定義を満たす間、保留対象薬の予定投与は保留し、退院時も同じ薬剤を処方から外す。乳酸が保留閾値以上の間はメトホルミンも保留する。
- AKI 合併症は、定義を満たした最初のクレアチニンの時点を発症とし、日次ループが記録した日より前にはせず、入院中のどのクレアチニンも満たさないときは記録しない。
- 退院判定は、AKI のクレアチニンがまだ新たなピークへ上昇している (一つ前の結果および障害開始以降のすべての結果より高い。Issue #4574)、発熱が続く、腎不全のカリウム・総 CO2 が続く、直近に血液透析を行った、のいずれかの間、延長上限の範囲で入院を続ける。上限に達した入院は施設への退院で終わる。値と出典は `reference_data/aki_response.yaml`。
- これらの所見は `clinical_course.discharge_criteria` の最後の名前付き退院基準である (Issue #4142)。`findings_unresolved_blocks_release` は所見が続く間の早期退院を妨げ、`findings_unresolved_keeps_at_ceiling` は `los_ceiling < target_los + discharge_extension_days(...)` の間 (発熱が続く間は発熱の上限、それ以外は腎の上限) 入院期間の上限で引き留める。上限は所見が未解決のときだけ読む。

### 腎代替療法 (`renal_replacement.py`)
- その日のカリウムまたは総 CO2 が適応を満たし、腎機能が回復しておらず、適応が `medical_response_days` 日前に既にあった入院日に透析 1 回が必要になる。1 回の実施で有効クリアランスが上がり、効果が薄れるとともに検査値が戻る。値と出典は `reference_data/renal_replacement.yaml`。
- 日ごとのループは入院日ごとに 1 回 `renal_replacement_step` を呼ぶ。その日の結果に対する高カリウム血症への対応と AKI の経過の後、乳酸の経過の前。初めて適応を認めた日、直近の透析日、その日の透析の Procedure (なければなし) を返し、ループがそれを入院に反映する。透析による state の変化は呼び出しの中で起きる (Issue #4140)。

### このモジュールに含めないもの
MAR の保留チェーンと入院時・退院時の腎機能による保留の薬剤一覧 (`drug_safety/reference_data/renal_medication_rules.yaml`。Issue #4207 で `drug_safety` へ移した)、2 つの呼び出し側の Cockcroft-Gault の入力と端の方針の統一と指示時点での用量決定 (設計 5.1・5.2 節の、後続の別途証明する段階)。
MAR の保留チェーンと `reference_data/renal_medication_rules.yaml` (`drug_safety` へ)、2 つの呼び出し側の Cockcroft-Gault の入力と端の方針の統一 (設計 5.1・5.2 節の、後続の別途証明する段階)。指示時点での用量決定は済んだ (Issue #4179)。
