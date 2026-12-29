# Changelog (日本語)

**clinosim** の全変更履歴は英語版 [`CHANGELOG.md (English)`](CHANGELOG.md)
に記載されています。

書式は [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) に基づき、
本プロジェクトは
[Semantic Versioning](https://semver.org/spec/v2.0.0.html) に従います。

- **MAJOR** — API / CIF / FHIR schema の非互換変更。
- **MINOR** — 後方互換な機能追加 (新モジュール、新 resource 型、
  追加 locale サポート)。
- **PATCH** — 後方互換なバグ修正、CIF / FHIR schema を変えない
  データ品質修正。

**決定論保証**: `(seed, hospital_config, country, start, end,
population)` タプル固定で、同一 MINOR 系列内の PATCH-only リリース
間で NDJSON 出力は byte-identical であること。MINOR リリースは
byte 出力を変更してよいが、変更内容は英語版 CHANGELOG に記録される
こと。

## 翻訳ポリシー

Changelog は release note の速さを重視する性質上、本 file は
英語版へのポインタとして最小に保っています。個別 release で
日本語圏開発者に load-bearing な変更 (JP-Core / JP-CLINS profile 変更、
JP 表示テキスト方針変更、JP 保険番号 opt-in 挙動変更等) が発生した
場合は本 file に該当 entry のみ日本語で追記する運用です。

英語版: [`CHANGELOG.md (English)`](CHANGELOG.md)。

## [Unreleased] (JP load-bearing 追記)

## [0.9.0] - 2026-12-30 (JP load-bearing 追記)

- **JP の検査 Observation に LOINC コードは付きません** (#4947 以降の JP コード体系化の帰結): JP の検体検査は JP-CLINS のローカルコードと JLAC10 (CoreLabo / Uncoded) で表します。LOINC が残るのは身体計測・各種スコア・水分出納・血液型などで、検査結果ではありません。LOINC 列を前提に読んでいる場合は `system` と `code` を直接見てください (ドキュメントの記述も #5255 で訂正)。
- **健診レコードと予防接種受診レコードの隠れた真値ラベル** (#5251): `condition_event.condition_type` が `health_checkup` / `vaccination_visit` になりました (以前は `known_disease` で疾患名が空)。FHIR 出力は変わりません。CIF 変化。
- **入院の経過が正常を越えて改善しなくなりました** (#5253): 体液量・酸塩基・血糖が反対側の異常まで振れなくなり、心不全入院の退院時心拍 (JP 3,000 人コホートの中央値) が 135 から 88 になりました。JP の入院データに広く影響します。CIF 変化。
- **小児に成人用量の抗菌薬が出なくなりました** (#5265): プロトコルが書きうる抗菌薬・抗真菌薬・抗ウイルス薬すべてに体重あたりの用量、新生児用量、または投与しない年齢を持たせました。レボフロキサシン・モキシフロキサシン・リファキシミンは 18 歳未満に出さず、代わりの薬に置き換えます。JP の小児症例の処方が変わります。CIF 変化。
- **退院時の抗菌薬が培養・感受性に沿うようになりました** (#5267): 入院中に報告された感受性が支持しない経口薬は、支持される経口薬か静注の継続に置き換わります。黄色ブドウ球菌菌血症は最後の陽性血培から 14 日間の静注になります。CIF 変化。
- **術前予防抗菌薬が単回投与になりました** (#5268): 膝関節置換術・手首骨折手術のセファゾリンが、切開の 45 分前に 1 回だけになりました (以前は入院中毎朝繰り返し)。JP は手術前日入院が多いため影響が大きく、1 入院あたり 15〜32 回から 1 回になります。CIF 変化。
- **高カリウム血症では ST 合剤を退院処方に載せません** (#5266): 入院中最後の K が 5.5 mmol/L 以上のとき、トリメトプリムを含む薬を退院処方と外来の処方更新から外します。CIF 変化。
- **常用アスピリンの用量が国別になりました** (#5264): JP は 100mg のまま、US が 81mg になりました。JP の出力は変わりません。
- **JP-CLINS のパッケージが `jp-eCSCLINS.r4` 1.13.0 になりました** (#5306): 日本向けのデータを作る前に `clinosim terminology fetch --country jp` をもう一度実行してください。生成されるデータは変わりません。
- **レコードの患者情報がその受診時点のものになりました** (#5285, #5302): 同じ年の後の受診で加わった病名・常用薬は、それより前のレコードには載りません。期間中に生まれた子の年齢・身長・体重・BMI も受診時点の値です。CIF 変化。
- **小児に成人用量で出ていた薬をすべて見直しました** (#5296, #5320): 5 種類は体重あたりの用量にし、9 種類は決めた年齢未満には処方しません (日本のベタヒスチンとエペリゾンは 15 歳未満)。CIF 変化。
- **期間中に発症した慢性腎臓病は G1〜G3a から始まります** (#5321): これまでは透析患者を含む構成比から病期を引いていたため、腎機能がほぼ正常だった人が発症と同時に末期腎不全になることがありました。CIF 変化。
- **消化管出血の入院では、持参の抗凝固薬と NSAID を止めます** (#5325): アピキサバン・リバーロキサバン・ダビガトラン・エドキサバン・ワルファリンは入院中、NSAID は入院中と退院処方で止めます。これまでは出血中の 13 日間セレコキシブが投与され、退院処方にも載っている患者がいました。CIF 変化。
- **収縮期血圧が 90 mmHg 未満のときは、血圧を下げる薬を投与しません** (#5326): 降圧薬・β遮断薬・利尿薬・硝酸薬が対象で、来院当日、深夜の測定の直後、死亡前の数時間、入院にならない救急外来の受診も含みます。1,000 人のコホートで US 12 回・日本 11 回あった投与が 0 回になり、保留として記録されます (#5335 を含む)。CIF 変化。
- **慢性心不全の患者の BNP は、増悪していないときも NYHA 分類に応じた値になります** (#5330): 分類 I〜IV の中央値は 83、235、459、1,119 pg/mL です。これまではほぼ毎回、正常範囲でした。CIF 変化。
- **BNP の結果が 0.0 pg/mL になりません** (#5338): BNP の個人内のばらつき (約 40%) を対数スケールで引くようにしました。平均とばらつきの大きさは同じです。3,000 人のコホートで US 394 件中 2 件・日本 888 件中 4 件あった 0.0 が 0 件になりました。CIF 変化 (BNP の結果)。
- **ふだんの血圧を、小児は年齢の正常範囲に合わせ、脈圧が小さくなりすぎないようにしました** (#5331): 正常上限を超える小児は 12〜20 % から約 5 % になり、「105/94」のような上下の差が極端に小さい値は出なくなります。CIF 変化。
- **JP の慢性疾患・通院・人名など、0.8.0 以降の CIF 変化は英語版 [`CHANGELOG.md`](CHANGELOG.md) の "What changed in the data (CIF drift)" にまとめています。**
- **増分生成 (`--save-state` / `--resume`) と `clinosim load`** が JP でも使えます。再開は削除を出さず、1 か月の追加で書き出されるのはデータセットの約 1 割で、追加にかかる時間も短くなりました ([増分生成](docs/reference/incremental-generation.ja.md))。

## [0.8.0] - 2026-12-24 (JP load-bearing 追記)

- **0.8.0 より前の版の取り下げ**: 0.6.4〜0.7.5 は、提供元が許可なく再配布することを認めていない第三者の用語の文言 (MEDIS の医薬品名、医科診療行為マスターの名称、WHO ICD-10 の英語名、厚生労働省の ICD-10 日本語名) を同梱していました。0.8.0 はこれらを同梱せず、利用者が `clinosim terminology fetch --country jp` で取得します。0.8.0 の公開後、それより前の版は PyPI から削除します (git のタグは残します)。0.8.0 に更新し、日本向けのデータを作る前に取得コマンドを一度実行してください。

- **JP の FHIR を日本のコード体系に (FHIR のみ)** (#4947, #4985, #4986, #4987, #4988, #4989, #4991, #4993, #4995):
  JP 出力から SNOMED CT・LOINC を外し、検体検査は JLAC10、検体検査報告書は
  JP Core の報告コード、文書は JP Core の文書コード、バイタルと社会歴は
  MEDIS 看護観察コードと JP の社会歴コード、処方カテゴリは JP Core の
  入院処方・外来処方・退院処方にしました。手技は 医科診療行為マスターの
  9 桁コード、ワクチンは厚労省薬価基準収載品目リストの YJ コード (リストにないワクチンは text のみ)、ICD-10 は厚労省
  ICD-10 (2013) の形式 (ドットなし、†・* 付き) で出力します。
- **JAMI パッケージと JLAC10 は取得して使う** (#4939, #4944):
  `clinosim terminology fetch --country jp` で取得します。未取得の
  ときは取得手順を示して停止します。JLAC10 の表示名は JAMI 表に従います。
- **JP の人名表を Wikidata (CC0) から作成 (CIF 変化 (JP)、MINOR 相当)** (#4948):
  姓約 980、男名約 3,500、女名約 1,450 (カタカナ読み付き)。生成される
  人名が変わります。
- **JP の臨床検査基準範囲を出典付きの値に (CIF 変化、MINOR 相当)** (#4940):
  JCCLS 共用基準範囲と Tietz の値の転載をやめ、各範囲が公開出典または
  シミュレーション設定を示します。判定フラグと `referenceRange` が
  多くの項目で変わります。
- **JP の慢性疾患を診断済み有病率に合わせ、通院間隔を調査値に (CIF 変化 (JP)、
  MINOR 相当)** (#5054, #5058, #5063, #5066): 2023 年患者調査 (表 159) の
  診断済み有病率に合わせ、高血圧・糖尿病・脂質異常症・COPD・うつ病は
  診断数が減り、CKD は約 10 分の 1 になります (維持透析は JSDT の
  人数に合わせます)。通院間隔は高血圧・2 型糖尿病・心不全・心房細動・
  虚血性心疾患が 2 か月ごと、脂質異常症・COPD・CKD が 3 か月ごとで、
  成人あたり外来受診は年 5.4 から 6.5 回になります。
- **人口をシミュレーション開始日で構築 (CIF 変化、MINOR 相当)** (#5045):
  固定の 2024 年ではなく開始日の年齢で人口を作るため、生年月日が 1〜2
  年ほど早くなり、年齢依存のケアはイベント日の年齢に一致します。
  `patients.csv` の `age` 列も最初の受診日の年齢になります (#5043)。

- **JP の参照値を出典に合わせて修正 (CIF 変化、MINOR 相当)** (Issue #4849):
  JP の肥満診断率は米国値の流用をやめて日本の請求データ研究の値に、
  マイナンバーカード・保険証の登録率は 2025 年の全国統計に合わせました。
  同じ seed でも JP の CIF が変わります。
- **JP の医薬品名を薬価基準収載品目リストから (CIF 変化 (JP)、MINOR 相当)** (#5112):
  MEDIS-DC の HOT コードマスターの同梱をやめ、YJ の品名と規格は同梱の厚労省
  薬価基準収載品目リストから読みます。カタログの YJ コード 60 件を同一成分・
  剤形・規格の収載品に置き換えたため同じ seed でも JP の CIF が変わります。
  リストにないワクチンの多くは Immunization が text のみ (YJ コードなし) に
  なります。
- **JP の ICD-10 名と診療行為名は取得して使う (FHIR のみ)** (#5110, #5111):
  厚労省 ICD-10 の日本語名 (JP は必須)・WHO ICD-10 の英語名 (任意)・診療行為
  マスターの名称は同梱をやめ、`clinosim terminology fetch --country jp` で
  取得します。取得済みなら出力は変わりません。

- **JP データセット preset の検査コードが JP-CLINS の JLAC10 に** (Issue #4815):
  `clinosim terminology fetch --country jp` で取得した JP-CLINS パッケージで
  preset を作るようになり、旧 5 桁 JLAC10 OID から JP-CLINS の JLAC10
  コーディングに変わります。JP preset が JP-CLINS 検査軸を満たさない場合、
  release は失敗します。

## [0.6.1] - 2026-09-10 (JP load-bearing 追記)

- **JP national YJ CodeSystem 完全 ship** (PR #1230, Issue #1220):
  jpfhir-terminology 2.2606.0 の CodeSystem は `content=fragment` (25,542
  中先頭 2,000、精神/神経薬領域のみ)。cardiovascular/respiratory/oncology
  系 YJ code が emit path で JP-CLINS eCS `nocoded` slice に downgrade
  され、MR 41.8 % / MA 25.1 % で医薬品識別不能状態。MEDIS 医薬品HOTコード
  マスター 2026-08-31 版から `content=complete` (23,923 concepts) の
  clinosim-shipped CS を新設し、canonical URL (`http://capstandard.jp/
  iyaku.info/CodeSystem/YJ-code`) は tx-server と同一 → downstream
  validator が clinosim CS を IG package で優先 load すれば `required`
  binding が完全解決。**MR NOCODED 41.8 % → 0.49 %、MA NOCODED 25.1 %
  → 0.08 % (JP p=10k 実測)**。同 PR 内で clinosim yj.yaml の 16 件
  fictitious code (`4291013F1029` 等) を real MEDIS-registered code に
  curation。Refresh script `scripts/refresh_authoritative_yj_full.py`。
- **17 oncology / hormonal / supplement drug YJ codes 追加** (PR
  #1234, Issue #1233): Oxaliplatin / 5-FU / Leucovorin / Capecitabine
  / Trastuzumab / Osimertinib / Pemetrexed / Carboplatin / Sorafenib
  / Bicalutamide / Lenvatinib / Leuprorelin / Tamoxifen / Anastrozole
  / 葉酸 / Cefcapene / アドエア (ICS+LABA)。yj.yaml + code_mapping_
  drug.yaml + drug_names_ja.yaml に real MEDIS codes を追加。以前は
  NOCODED downgrade されていた化学療法 regimen (FOLFOX/CarboPem/
  Trastuzumab/LHRH) 等が real YJ code で emit。
- **JP F33 / F41.1 chronic prevalence config 追加** (PR #1240, Issue
  #1239): `clinosim/locale/jp/demographics.yaml` に F33 (反復性うつ病、
  ~1-2%) と F41.1 (全般性不安障害/GAD、~0.8-1.5%) の prevalence
  定義を追加 (US 側は 2026-09-05 で追加済、JP mirror 漏れ)。JP p=10k
  で F33 = 0 → ~150-200 件 emit 見込み。合わせて `codes/data/icd-10.yaml`
  に F33 / F41.1 の canonical JA display を追加。
- **companion vaccination encounter (`ENC-VAX-*`) の Z23 reasonCode +
  日本語 chief_complaint「予防接種」+ VAX narrative dispatch** (PR
  #1216 / #1229 / #1238): 2026-09-06 で導入した companion vaccination
  encounter が FHIR emit 側で親 IMP encounter の admission dx (熱傷等)
  を reasonCode に inheriting していた defect を root-cause 修正。
  Encounter-scoped Z23 で正しく emit + 実際の attending physician が
  stamp される + narrative 内容も encounter-scoped context (「予防接種
  のため来院」) で生成される。
- **JP-CLINS eCS 全般の validator-reference-integrity 品質改善** (2026-09-08
  wave 全体): in-hospital-death case の in-mortem-timestamp resource
  drop → parent resource の dangling refs を PR #1226/#1232/#1236 で
  3-pass scrubber として一括 fix。JP p=10k で dangling FHIR references
  2,509 → 0。

## [0.6.0] - 2026-09-07 (JP load-bearing 追記)

- **2026-09-06 実測 defect fix 3 件** (2026-09-06 → 2026-09-07):
  - **JP 抗癌剤 canonical katakana** (PR #1170、Issue #1168 Cat A/B):
    `chronic_medications.yaml` 側で `drug_ja` 定義済だが
    `drug_names_ja.yaml` 側に未登録だった 14 薬 (Osimertinib →
    オシメルチニブ / Sorafenib → ソラフェニブ / Lenvatinib →
    レンバチニブ / 他 11 薬) を追加。localize 抜けが解消され JP
    narrative の EN 混入が消える。
  - **Rule 5 Section A に stage/persistence 語彙追加** (PR #1170):
    従来は mild/moderate/severe しか対象化されていなかったが、
    Stage / Level / Grade / persistent / intermittent を追加。
    prompt v15 → v16。case-insensitive 明示、「Mild persistent」
    → 「軽度持続」の複合形も enumerate。
  - **admission_hp EN 出力 Kanji 見出し混入 fix** (PR #1169、
    Issue #1167): 【評価】/【薬物療法】等 5 見出しの locale 分岐を
    prompt に明記。target_language=en 時は "Assessment /
    Medications / Diagnostics / Patient Education / Planned Length
    of Stay" に切り替わる。US p=100 で 4/859 doc が Kanji 混入 → 0 化。
- **calendar-day filter fix (progress-note vitals grounding)** (PR
  #1171、Issue #1166): `_filter_vitals_for_day` + 3 sibling
  helper が `timedelta.days` を使っており、20:23 admission だと
  day_index=1 が 2026-03-20 evening + 2026-03-21 daytime の 2 暦日
  にまたがっていた → LLM が Objective (day-1 evening) と別日 (day-2)
  の T=38.5°C spike を "today's" として引用する Rule 1 GROUNDING
  drift。calendar-day 化 (`(ts.date() - adm_dt.date()).days`) で解決。
- **疾患別 nursing content pilot (5 疾患)** (PR #1165): 従来 nursing
  content は chronic ICD-10 の 6 prefix のみ由来だったので、
  COPD 増悪 / DKA / HF 増悪 / 細菌性肺炎 / 脳梗塞 全て同一な内容が
  emit されていた。`nursing_content.yaml` に急性疾患軸を追加、NANDA-I
  / NIC / AHA-ADA-ATS-ASA 患者向け教育資材ベースで疾患別 nursing
  diagnosis / care plan / patient education を格納。
- **JP 完全生命表 (MHLW 2020 第23回) 導入 + natural_death lifecycle 完成** (PR #1147/#1150/#1152/#1153、2026-09-05 C11g-1〜5):
  `clinosim/locale/shared/actuarial_life_table.yaml` に JP MHLW 生命表 (男/女、
  0-110 歳 5 年帯 qₓ) を追加、`clinosim.modules.natural_death.NaturalDeathEnricher`
  が per-person Bernoulli で自然死日をサンプリング、`is_alive_at(t)` を 4
  イベント dispatcher に配線、`Patient.deceasedDateTime` + `Patient.active=false`
  を deceased record に emit。JP p=10000 s326 1yr で 204/5,529 = 3.69% が
  deceased 化、死亡日以降の encounter は完全に 0 (jp-core-patient 準拠)。
- **JP 肺炎 (J18) hospital-cohort target band を (4, 14) に拡張** (PR #1145、
  Issue #1115): 高齢者向け急性期病院の入院来院 cohort では J18 有病率が
  一般人口ベンチマーク (~2%) より高いのが実運用通例なので、
  `scripts/verify_medical_stats.py::HOSPITAL_COHORT_TARGET.JP` に該当バンド
  を明示化し `OK-HC` verdict とした。JP demographics YAML は変更なし。
- **JP がん有病率を benchmark band 内へ -30%** (PR #1124、Issue #1112):
  MHLW cancer registry ベース。JP demographics YAML `chronic_prevalence.C**`
  の band を再校正。
- **外来 follow-up 診療科 resolver 化**: 従来 `outpatient.py` が
  post-discharge / chronic / screening / pediatric すべての外来 follow-up
  encounter で `department_id="internal_medicine"` を hardcode し、
  外傷 (外科入院) 後のフォローが内科、AFib/HF chronic フォローが内科、
  colonoscopy screening が内科、well-child / mammography / 予防接種が
  内科 に落ちていた。新規 resolver
  `simulator/outpatient_dept.py::resolve_outpatient_department` が
  (visit_type × 疾患/screening code) → 専門科 mapping と既存
  `hospital_ops.resolve_department` (yaml の `department_rollup` 経由で
  available_departments に collapse) を合成し、post-discharge は
  入院時 `department_id` を継承 (継続診療の臨床整合)、chronic 心疾患
  (I25/I48/I50/I20/I21/I26) → 循環器内科、chronic GI → 消化器内科、
  M81 骨粗鬆症 → 整形外科、colonoscopy screening → 消化器内科、
  well-child / mammography / 健診 / 予防接種 → 総合診療科 (primary_care)、
  それ以外 (I10 HTN / E11 DM / E78 dyslipidemia / N18 CKD / J44 COPD /
  E03 hypothyroid 等 = 日本の外来実務で 内科 fallback) → internal_medicine
  へ振り分け。JP p=10000 s500 sample で **post_discharge 265 件 (34.2%) と
  chronic + screening 15,316 件 が正しい診療科へ再配置**。
  `hospital_operations.yaml` / `hospital_small.yaml` の rollup に
  `pediatrics: primary_care` / `obgyn: primary_care` / `dermatology:
  primary_care` を追加 (この 50-bed 病院に無い OPD 専門科の fallback
  先を明示化)。RNG 影響: `assign_staff("rounds", dept)` の pool が
  変わることで各 outpatient encounter 内の RNG stream が shift する
  が、per-encounter phase RNG なので他 encounter に伝播しない
  (inpatient / ED / narrative pipeline は byte-identical 保持)。

## [0.3.0] - 2026-08-22 (JP load-bearing 追記)

- **JP-CLINS MedicationRequest `timing.code` を MHLW `MedicationUsage_ePrescription` 実 code 化**: 従来 100% dummy `0X0XXXXXXXXX0000` だったが、薬剤クラス + freq + route heuristic により **85.86% の dosage に実 MHLW code** を付与 (statin→就寝前、PPI→朝食前、biguanide→朝夕食後、抗生剤→毎食後 等)。route filter (`_NON_ORAL_ROUTE_MARKERS`) により **oral code は `route=経口` の record のみに emit**、意味的に正しくない oral code emit を排除。残 14.14% dummy は MHLW oral CS 未収載 route (吸入/静注/皮下注/筋注/舌下/直腸 等)、spec-legit の JP-CLINS uncoded fallback。
- **narrative text 内の JP 生 token localization**: `staff_id` (`DR-CA-002` → `加瀬 幸男 医師`)、`severity` (`mild` → `軽度`)、`oxygen_device` (`nasal_cannula` → `経鼻カニューレ`)、`fall_risk_level` (`high` → `高リスク`) をすべて template 層で source-fix (LLM が verbatim preserve するので template で resolve すれば FHIR emit にも反映)。従前の Composition post-hoc walker (`_localize_practitioner_ids_in_text`) は defence-in-depth として維持。
