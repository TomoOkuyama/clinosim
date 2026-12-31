# population — 診療圏の人口とライフイベント

> 英語版 [`SPEC.md`](SPEC.md) の日本語版です。内容は英語版と同じです。

## 目的
病院の診療圏の人口を、世帯と個人 (Layer 1) として生成・維持し、その人口の年ごとの出来事を進める。加齢、地域での死亡、急性疾患の発症、慢性疾患のフォローアップ・検診・予防接種・小児・妊娠・化学療法の受診カレンダー、新生児である。このモジュールは病院の全受診の起点であり、人口に存在しない人は受診しない。

このページはコードが実際に行うことを記述する。公開 API、ファイル一覧、ライフサイクルの要約は [`README.ja.md`](README.ja.md) にあり、定数はすべて `_household_thresholds.py`、`_population_thresholds.py`、`_population_workflow_thresholds.py`、`clinosim/locale/` 以下の locale ファイル、`reference_data/` にある。

## 入力
`generate_population(size, country, rng, start_date=None, demo=None)` は人数、国、乱数生成器、シミュレーション期間の初日を受け取る (simulator は `time_range` の開始日を渡す。`None` なら `SimulatorConfig` の既定期間の開始日)。人口統計は `clinosim/locale/<country>/demographics.yaml` (年齢分布、性比、慢性疾患の有病率、生活習慣、疾患の発生率、以下に挙げるその他の表)、氏名と住所は locale の氏名・住所ファイルから読む。以降の関数は、registry、年 (と月)、導出した乱数生成器を受け取る。

## 出力
- `PopulationRegistry` (`engine.py`): `households` (`Household` のリスト)、`persons` (id をキーとする `PersonRecord` の dict)、`initial_person_ids` (初期生成の終了時点に存在した id の集合。後から加わった人、たとえば新生児は含まれない)。
- `Household`: `household_id` (`HH-000001` ...)、`members`、`region`、`identity_latent` (identity enricher が、世帯内の保険証保有の相関に使う世帯の潜在値)。
- `PersonRecord`、`HospitalizationSummary`、`LifeEvent` (`clinosim/types/population.py`)。
- `generate_monthly_events` と `generate_healthcare_calendar` が返す `LifeEvent` のリスト。

## 依存
- `locale` の loader (人口統計、氏名、住所、慢性疾患のフォローアップ、周産期、化学療法レジメン、生命表、死亡 SMR、単一遺伝子疾患)、`disease` (`load_disease_protocol`、`sample_severity`)、`pediatric` (`generate_pediatric_events`)、`immunization` (インフルエンザワクチンの規則)、`encounter` (検診スケジュール)、`longitudinal` (`initial_snapshot`、`advance_one_year`)、`allergy` と `identity` (アレルギーの変化、新生児の identity)。
- このモジュールは `healthcare_system` も `facility` も import しない。診療圏の人数は実行時の `size` 引数である。

---

## 初期人口

### 世帯と個人

世帯が生成の単位である。`size` 人に達するまで世帯を順に開く。`n_households = size / average_household_size` (人口統計の値、既定 2.5) は出発点の見積りにすぎない。各世帯について、次の順に抽選する。住所 (構成員で共有)、固定電話 (locale の世帯固定電話保有確率による)、世帯の姓、人数 (`(1, 2, 2, 3, 3, 4)` から。1〜4 人で、2 人と 3 人が多い)。個人 ID は生成順に `POP-000001` ... である。世帯類型 (高齢単身、核家族、三世代など) はモデル化していない。世帯は、年齢と性別を独立に抽選した 1〜4 人の集まりである。構成員は住所と固定電話を共有し、国の姓の規則が構成員が世帯の姓を共有するかを決める。

### 個人の抽選順

`_generate_person` は、1 つの master 乱数生成器から次の固定の順で抽選する。年齢、性別、生年月日、血液型、BMI、生活習慣 (喫煙・飲酒)、名、姓、慢性疾患、受診閾値、携帯電話、職業、人種、民族。そのあとで単一遺伝子の状態、60 歳未満の CKD、longitudinal の初期化を行う。順序や抽選回数を変えると、以降のすべての人が変わる。

- **年齢と性別**: `age_distribution` から年齢帯 (入力の目標は、診療を受けた患者集団ではなく一般の国勢調査人口。README 参照)、帯の中の一様な整数年齢、`sex_ratio` (年齢別の表があればそれ、なければ単一の値) による男性確率。生年月日は、開始日時点の年齢が抽選した年齢にちょうど一致するよう置いた一様な月日 (誕生日の年は、その月日が開始日の月日以前なら `start.year - age`、そうでなければその 1 年前。閏日のない年の 2 月 29 日は 2 月 28 日にする)。そのため 0 歳の人は開始日までの 12 か月に生まれており、初期コホートの全員が開始時点で既に生まれている。保存される年齢は開始日時点の年齢で、実行中は進めないため、後の受診日では `birthDate` から求めた年齢より 1 歳遅れることがある。
- **血液型** は locale の分布から。**Rh 因子** は抽選ではなく `sha256(person_id + 国の salt)` から導出する。
- **BMI**: `demographics.yaml` の `physiology.bmi.<M|F>` の `Normal(mean, std)` を `physiology.bmi.clamp` に clamp する。小児 (18 歳未満) は国・性別・年齢の成長曲線の平均と SD (`pediatric_anthropometry`) を使う。身長は人物には保存しない (patient activator が抽選する)。
- **生活習慣**: 20 歳以上 (`LEGAL_ADULT_AGE`) の人は、性別ごとの `lifestyle_distribution` から喫煙と飲酒を抽選する。それより若い人は抽選なしで `never` / `none`。
- **氏名・電話・職業**: 性別に合う名と、国の命名規則による姓。15 歳以上 (`MOBILE_PHONE_MIN_AGE`) は携帯電話。職業は `occupation_distribution` から。未成年は発達段階のラベル (3 歳未満 `infant`、3〜5 歳 `preschool`、6〜11 歳 `elementary_student`、12〜14 歳 `middle_school_student`、15〜17 歳 `high_school_student`、65 歳以上 `retired`)。
- **受診閾値**: `Normal(mean, sd)`。平均は locale の `care_seeking` の年齢帯別の表、SD は `threshold_sd` (既定 0.12)。0.05〜0.90 に clamp する。出来事の重症度が閾値を超えると、人は病院での受診を求める。
- **人種と民族** は locale の分布から一度だけ抽選し、人物に保存する (locale に無ければ空)。

### 慢性疾患

`chronic_prevalence` の各コードは、周辺分布を保つ確率でのベルヌーイ試行で決まる (README の「Marginal-preserving prevalence」参照)。確率は `min(1, base_prevalence / E[複合乗数] * 併存症乗数 * 生活習慣乗数)` で、乗数は `comorbidity_correlations` (先に抽選されたコードが後のコードを押し上げる) と `lifestyle_risk_multipliers` (BMI の区分、喫煙) による。コードは一方の性に限定することも、反対の性を加える `by_sex` 形式にすることもできる。抽選の後に、うつ病の排他規則 (`condition_mutex.yaml`: F31 は F32 と F33 を、F33 は F32 を落とす) を適用し、現在喫煙者に `F17.210`、多量飲酒者に `F10.20` を付ける (抽選なし)。E66 の問題はここでは付けない (`e66_bmi` enricher が文書化した割合で肥満を付ける)。単一遺伝子疾患は保因者状態を持ち (`single_gene_inheritance`、発症者には疾患コードを付ける)、60 歳未満の CKD は `ckd_under60_prevalence.yaml` から割り当てる。日本の CKD (`N18`) は厚生労働省 患者調査 2023 表 159 の診断済み有病率 (40-59 / 60-69 / 70 歳以上で 0.34 / 0.97 / 1.35 %) に従う。この数には透析患者が含まれるため、日本は `CKD G5` の割合が大きい独自の開始ステージ構成 (`locale/jp/stage_initial_distribution.yaml`) を持つ。ステージは stage モデルが、率は locale が持つ。年間の CKD 発症率も locale (`locale/jp/chronic_onset_rates.yaml`、18-59 歳で共通の 0.2 % に代えて年 0.015 %) が持つ。米国の CKD も診断済み有病率 (NHIS 2018 で成人の 2.4 %、年齢の形は CDC の有病率に合わせ 18-39 / 40-59 / 60 歳以上で 1.0 / 2.0 / 5.0 %) に従い、独自の開始ステージ構成 (`locale/us/stage_initial_distribution.yaml`) と発症率 (`locale/us/chronic_onset_rates.yaml`、18-59 歳で年 0.05 %) を持つ (Issue #5069)。longitudinal の履歴は `start_date` の年で初期化する (成人の BMI の潜在値はその人の BMI から始める)。

### 個人レコード

Layer 1 のレコードは `clinosim/types/population.py::PersonRecord` である (`clinosim.modules.population` が再 export する)。

```python
@dataclass
class PersonRecord:
    # Identity / demographics
    person_id: str
    household_id: str
    age: int
    sex: str                               # "M" | "F"
    date_of_birth: date
    family_name: str = ""
    given_name: str = ""
    phonetic: str | None = None
    blood_type: str = "A"                  # "A" | "B" | "O" | "AB"
    rh_factor: str = "+"                   # "+" | "-"
    race: str = ""                         # US only; "" when unassigned
    ethnicity: str = ""
    # Address and contact (household level)
    postal_code: str = ""
    state: str = ""
    city: str = ""
    address_line: str = ""
    phone_home: str = ""
    phone_mobile: str = ""
    guardian_contact_name: str = ""        # newborn: the mother as guardian contact
    guardian_contact_phone: str = ""
    guardian_contact_relationship: str = ""
    guardian_contact_sex: str = ""         # newborn: the mother's sex / v3-RoleCode / name parts (Issue #3599)
    guardian_contact_role: str = ""
    guardian_contact_family_name: str = ""
    guardian_contact_given_name: str = ""
    emergency_contact_name: str = ""       # adult: chosen at the first adult activation, reused after
    emergency_contact_relationship: str = ""
    emergency_contact_sex: str = ""        # the contact's sex, specific v3-RoleCode and name parts (Issue #3599)
    emergency_contact_role: str = ""
    emergency_contact_family_name: str = ""
    emergency_contact_given_name: str = ""
    marital_status: str = ""               # adult: drawn at the first adult activation from locale marital_status.yaml, reused after
    # Health summary
    chronic_conditions: list[str]          # ICD codes only
    chronic_tracked_from: int | None = None   # first simulated year the aging step ran
    chronic_first_year: dict[str, int]     # code → first simulated year it was held
    current_medications: list[HomeMedication]
    occupation: str = "other"
    bmi: float = 22.0
    smoking_status: str = "never"          # "never" | "former" | "current"
    alcohol_use: str = "none"              # "none" | "social" | "heavy"
    allergies: list[Allergy] | None = None # None = allergy enricher not run yet
    atopic_predisposition: float = 1.0
    carrier_status: dict[str, str]         # single-gene ICD → "normal" | "carrier" | "affected"
    longitudinal_history: list[YearSnapshot]
    state_periods: list[TemporalStatePeriod]  # e.g. state_type="pregnancy"
    chronic_onset: dict[str, date]         # code → the one onset date every record of the person shows
    held_medications: list[HeldMedication] # home medications a disease protocol held at a discharge
    maintenance_dialysis: bool = False     # CKD G5 person on maintenance dialysis (sticky)
    # Vital status / enrollment
    date_of_death: date | None = None      # written only by record_death()
    death_place: str | None = None         # "hospital" | "community"
    death_datetime: datetime | None = None # time of an in-hospital death (expired discharge); None if known by date alone
    enrollment_start: date | None = None      # newborn: day after birth-stay discharge
    # Healthcare engagement / hospital history
    care_seeking_threshold: float = 0.3
    has_visited_hospital: bool = False
    visit_count: int = 0
    last_discharge_date: date | None = None
    last_encounter_id: str | None = None
    last_disease_id: str | None = None
    hospitalization_history: list[HospitalizationSummary]
    identity: IdentityTimeline | None = None
    visit_ledger: OutpatientVisitLedger    # outpatient bookkeeping shared across yearly profiles

    # Derived / methods
    is_alive -> bool                       # read-only property: date_of_death is None
    def record_death(self, when: date, place: str, at: datetime | None = None) -> None   # earliest death wins
    def is_alive_at(self, when: date) -> bool
    def in_population_at(self, when: date) -> bool           # alive and enrolled
    def in_population_during(self, start: date, end: date) -> bool
    def note_chronic_conditions(self, year: int) -> None     # fills chronic_first_year
    def get_active_state(...), has_active_state(...), state_history(...)
```

`PersonRecord` には就業状況、保険種別、ヘルスリテラシーは無い (これらは Layer 2 の `PatientProfile` にあり、保険は `identity` にある)。妊娠は独立した状態オブジェクトではなく、`state_periods` の `TemporalStatePeriod` である。

---

## シミュレーションの各年

forward loop (`clinosim/simulator/phases/_forward_loop.py`) が以下の関数を呼ぶ。loop の順序は README の「Population lifecycle (as implemented)」にある。

### 年の境目 (`aging.advance_population`)

1 月 1 日に生存している全員について、その年の life-event stream から導いたその人専用の子生成器で、次を行う。シミュレーション期間に入る年の部分についての地域死亡の抽選 1 回、脳卒中後遺症への移行、アレルギーの変化、longitudinal の 1 年進行 (`advance_one_year`: 慢性疾患の発症と stage の進行。併存症による進行乗数を使う)。最初の年次処理で `chronic_tracked_from` と `chronic_first_year` を記録する。

### 地域での死亡 (`mortality.py`)

地域での死亡の年間確率は `q = qx(age, sex) * SMR_i / (同じ年齢帯・性別で 1 月 1 日に生存している人の SMR の平均) * community_death_share` である。`qx` は `locale/shared/actuarial_life_table.yaml` (5 歳階級、locale と性別別。ブロックの無い locale は US のブロックを使う)、`SMR_i` は `condition_mortality_smr.yaml` による人物の疾患 SMR の幾何平均 (BMI 30 以上の成人には、E66 の問題ではなく実測 BMI から肥満の SMR を与える)、`community_death_share` は全死因の死亡のうちこの病院の入院外で起こる割合 (locale 別) である。確率の上限は 0.95。一部の年だけ曝露がある場合 (期間の開始、出生) は `1 - (1 - q)^fraction` で、死亡日は曝露期間の中で一様に決める。院内死亡は入院シミュレータから来る。どちらも `PersonRecord.record_death` で記録され、最も早い死亡が採用される。

### 月ごとのイベント (`generate_monthly_events`)

月の 15 日に人口に属している (`is_in_population_at`) 全員について、locale の `disease_incidence` の各項目で次を行う。`event_type: elective_admission` (予定入院) の項目はここでは抽選しない。`generate_elective_bookings(registry, year, month, master_seed, country, ...)` が同じ手順を人・疾患・月ごとの専用 stream で抽選し、forward loop が 2 か月先に予約する。これにより、入院前の術前評価受診をその日になった時点で行える (Issue #5211)。

1. 病院に無い入院病棟 (`requires_inpatient_ward`) を要する項目、または前提疾患 (`prerequisite_condition`、列挙されたコードのどれか 1 つ) を持たない人は飛ばす。
2. 月間の率は `age_rate / 100000 / 12`。`age_rate` は、本人が下限年齢に達している最も高い `age_rates` の帯の値で、女性には `sex_ratio_female`、その月の `seasonal_modifiers` を掛ける。
3. その疾患の `risk_factors` のうち本人に当てはまる行の倍率を、書かれた順に掛ける (`ckd` や `obesity` のような人の語彙の条件、または本人の `occupation`・`smoking_status` の水準ごとの倍率。`docs/design-guides/decision-points-spec.ja.md` §3)。`keeps_overall_rate: true` の行があれば、同じ年齢帯・性別の人でのそうした行の積の平均で割る。続けて、同じ疾患で過去に入院していれば 1.5 倍 (`PRIOR_HOSPITALIZATION_RECURRENCE_MULTIPLIER`)。
4. 率に対する `rng.random()` が 1 回でイベントの有無を決め、重症度は疾患プロトコルから抽選する (`sample_severity`)。
5. 疾患が `always_hospitalize` なら病院での受診が必要、そうでなければ重症度が、人物の受診閾値 (発生率項目の年齢帯別・一律の閾値修飾子を掛けたもの) を超えたとき病院での受診が必要になる。

「原因不明」の病態は、`unknown_conditions.min_age` (既定 40) 以上の人に、確率 `base_rate * (1 + (age - min_age) * age_factor)` (既定 0.00008 と 0.005)、表からのパターン、`Beta(2, 3)` の重症度で発生する。そのあと、病院での受診が必要な既知疾患のイベントは、70 歳以上で慢性疾患が 2 つ以上の人では確率 0.18 (locale の `mixed_conditions` 表の既定値) で `mixed` イベントになる。入院に至らない救急受診は、ここではなくシミュレータの ED 枠の段階で抽選する。

### 年ごとの医療カレンダー (`generate_healthcare_calendar`)

その年に人口に属する各人について、その年のカレンダー stream の子生成器から:

- 小児の受診 (`pediatric.calendar.generate_pediatric_events`)。
- 妊娠のライフサイクル (下記)。
- `chronic_followup` のスケジュールを持つ疾患がある人の慢性疾患フォローアップ受診: その人の疾患の最短の間隔 (国ごとの間隔 `locale/<cc>/chronic_followup_interval.yaml` が共有の間隔に代わる。日本は高血圧・糖尿病・脂質異常症・COPD を 1 か月、心不全・心房細動・冠動脈疾患を 2 か月とする、Issue #5057・#5062)、年に最大 6 回 (`CHRONIC_VISITS_MAX_PER_YEAR`、日本のファイルは 12 回)、最初は 1 月から間隔と 3 月のうち短い方までのランダムな月。
- 40〜89 歳の年 1 回の健康診断 (4〜10 月)。locale の `annual_screening_participation` による参加率。
- 65 歳以上、または慢性疾患が 2 つ以上の人の 10〜12 月のインフルエンザ予防接種。接種率は免疫スケジュールの年齢・性別別のシーズン接種率 (なければ `flu_vaccination_probability`、既定 0.5)。ワクチンが使える年齢 (6 か月) からのみ。
- 大腸内視鏡とマンモグラフィの検診は、プロトコルの `screening_schedule` (対象年齢と性別、年間受診率、間隔) による。人ごとの周期の位相はハッシュで決まるので、10 年ごとの検診は毎周期同じ枠に入る。
- `E11.9` の人の糖尿病網膜症の検診。
- 固定の属性を持つ人の受診 (現在喫煙者の禁煙外来、膝関節症の整形外科注射)。
- `chemo_regimens.yaml` にレジメンを持つがんコードの化学療法サイクル: レジメンは人ごとの stream (`chemotherapy_regimen_seed`) で選ぶので、カレンダーと patient activator が一致する。サイクルはレジメンの間隔でランダムな開始日から繰り返し、`course_cycles` と 1 年に収まるサイクル数が上限。

### 妊娠のライフサイクル

妊娠中でない 15〜49 歳の女性に対して、`shared/perinatal.yaml` の年齢帯別 `annual_conception_rate` (国別) に対するベルヌーイ試行を行う。妊娠すると、最終月経はその年のランダムな日、分娩予定日は最終月経 + 280 日 (`gestation_days`) とし、`resolve_pregnancy_outcome` が母の年齢 (`abortion.probability_by_age`) で分娩か中絶かを決める。中絶は `induced_share_by_age` で人工 (退院時診断 `O04.5`)、そうでなければ自然 (`O03.9`)。中絶は最終月経の約 10 週後 (70 日、前後 14 日) の 1 件のイベントで、期間は `aborted` で閉じる。分娩の場合は `TemporalStatePeriod(state_type="pregnancy")` を、分娩予定日 (分娩予定日に -7〜+7 日のずれを加えたもの) と `complications.bernoulli_draws` から抽選した合併症とともに開く。妊娠中の各年に、カレンダーが 12、24、36 週の妊婦健診を出し、分娩予定日のある年に分娩と 2 回の産後健診 (7 日後と 28 日後) を出して、期間は `delivered` で閉じる。妊娠中の女性は、妊娠の抽選を行わない。

### 死亡、新生児、登録

- **死亡** は人ごとに一度だけ記録される (`record_death`、場所は `hospital` か `community`)。院内死亡は時刻を保持する。入院の途中や期間の終了後に当たる死亡日の扱いは、README にある。
- **新生児**: `newborn.register_newborn` が、分娩側の新生児プロファイルを母の世帯の `PersonRecord` に昇格させる。血液型と Rh 因子は親から (`inheritance.py`)、単一遺伝子の状態も親から (`single_gene_inheritance.py`) 受け継ぎ、受診閾値と出生年の死亡の抽選は分娩の乱数生成器から行う (`person_init.py`)。新生児は出生時入院の退院翌日に登録される (`enrollment_start`)。
- 人口の移動 (転入・転出) はモデル化していない。

---

## 未実装

このページの以前の設計は、コードに無いことをいくつか述べていた。

- 世帯類型 (高齢単身、夫婦、核家族、三世代、ひとり親など) とその割合、および世帯内でのリスク因子・感染・ヘルスリテラシーの相関。世帯は、独立に抽選した 1〜4 人である。
- 病院の規模による診療圏の人数の設定。人口の人数は `size` 引数である。
- `CareSeekingDecision`、`ReferralContext`、`TransientVisitor`、習慣的な病院通い、紹介経路の確率、受診の時間制約による遅れ、セルフケアのエスカレーションのモデル。受診を求める規則は、月ごとのイベントでの「重症度が本人の閾値を超える」だけで、世帯の地域、距離、かかりつけ医は保存しない。
- 世帯レベルのライフイベント (配偶者の死亡、世帯の変化としての出生) と `disease.get_monthly_incidence` 関数。発生率は locale の `demographics.yaml` から来る。
- 過去の入院記録の初期投入 (開始時点の既往入院) と、期間全体について事前に決める地域死亡日。地域での死亡は年ごとに抽選する。
- 元の個人レコードにあって `PersonRecord` に無い項目: `employment_status`、`insurance_type`、`health_literacy`、`cause_of_death`、`pregnancy_state`、`checkup_compliance`、`checkup_type`、`primary_care_clinic_id`、`visit_time_constraint`、`last_visit_date`、`active_patient_record_id`。
