# 正準 patient profile fixture ライブラリ (AD-66)

narrative 回帰テスト (`tests/regression/test_narrative_profiles.py`) が使う、決定論的な患者シナリオの fixture です。各 profile は次のファイルで構成されます。

- `<profile_id>.yaml` — 入力 (PatientProfile スキーマ。`clinosim/types/config.py:PatientProfile` を参照)
- `<profile_id>.llm-expectations.yaml` — LLM 出力に対する意味上の期待
- `<profile_id>/template/<document_id>.json` — seed 42 での template narrative の期待出力。**1 文書 1 ファイル**
- `<profile_id>/llm-mock/<document_id>.json` — `narrate --provider mock` の期待出力。1 文書 1 ファイル (LLM の variant は `llm-<tag>`)

文書 id (`doc-<encounter>-<hash>-NN[-shift]`) がファイル名で、各ファイルは `json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True)` に末尾の改行を足したものです。変更の単位が文書なので、1 つの記録を動かす pull request が書き換えるのは 1 ファイルで、2 つの pull request が衝突するのは同じ文書を動かしたときだけです。

golden には、用語体系の提供元が権利を持つ名称 (厚生労働省の ICD-10 日本語名称、WHO の ICD-10 title、診療行為マスターの名称) を置きません。そうした名称は `{system:code}` (例: `{icd-10-mhlw:A04.7}`) として保存します。`clinosim regenerate-goldens` がトークンを書き、回帰テストは生成結果に同じ処理をしてから比較します (`clinosim/simulator/golden_tokens.py`)。どちらも `clinosim terminology fetch --country jp` が導入する提供元のファイルを必要とします。

このライブラリは、narrative の出力 (template と LLM) を回帰テストするための決定論的な基準です。

## Profile (6 件)

| Profile ID | 疾患 | 重症度 | Archetype | 国 |
| --- | --- | --- | --- | --- |
| `jp_inpatient_bacterial_pneumonia` | bacterial_pneumonia | moderate | smooth_recovery | JP |
| `us_inpatient_acute_mi` | acute_mi | severe | plateau | US |
| `jp_icu_sepsis_hai_clabsi` | sepsis (+HAI) | severe | dip_then_recovery | JP |
| `us_inpatient_diabetic_ketoacidosis` | diabetic_ketoacidosis | severe | smooth_recovery | US |
| `jp_inpatient_copd_exacerbation` | copd_exacerbation | moderate | dip_then_recovery | JP |
| `us_inpatient_hemorrhagic_stroke` | hemorrhagic_stroke | severe | dip_then_recovery | US |

## 命名規則

`<country>_<encounter_type>_<condition_slug>.yaml`
- `country`: `us` / `jp`
- `encounter_type`: 現在は `inpatient` / `icu`。`ed` と `outpatient` の profile はまだありません
- `condition_slug`: disease_id をそのまま使う

## 新しい profile の追加

1. 最も近い既存の `<profile>.yaml` をコピーして、フィールドを編集する
2. `profile_id` が新しいファイル名の stem と一致することを確認する (一致しないと loader がエラーにする)
3. `disease_id` が `clinosim/modules/disease/reference_data/` に存在し、選んだ `archetype` がその疾患の `course_archetypes` にあることを確認する
4. 最初の golden を生成する:
   ```bash
   clinosim regenerate-goldens --profile <new_profile_id>
   clinosim regenerate-goldens --profile <new_profile_id> --provider mock
   ```
5. `<new_profile_id>/template/` 配下のファイルを手で確認する。内容は妥当か
6. YAML と golden ディレクトリを一緒にコミットする (AD-66 の規則 1: YAML を変えたら golden の再生成も同じ PR に入れる)
7. 回帰テストで確認する:
   ```bash
   pytest -m regression -k <new_profile_id> -q
   ```

## 意図した narrative の変更後に golden を再生成する

template の narrative ロジックを意図して変えた (例: H&P の template にセクションを追加した) とき、golden に差分が出ます。手順は次のとおりです。

1. narrative の変更を行う
2. golden を再生成する: `clinosim regenerate-goldens --all` (template) と `clinosim regenerate-goldens --all --provider mock` (llm-mock)。再生成は、内容が変わったファイルだけを書き換え、新しい文書のファイルを追加し、もう生成されない文書のファイルを削除します (`--profile <name>` と `--provider` で 1 つの profile と 1 つの variant に絞れます)
3. `git status --short tests/fixtures/patient_profiles` と `git diff tests/fixtures/patient_profiles` で差分を確認する。変わったファイル 1 つが、1 つの profile・1 つの variant の 1 文書です
4. **想定外の差分 = 回帰の疑い**。実装を戻すか直す
5. **想定どおりの差分** = YAML と golden を同じ PR でコミットする

rebase で golden ファイルが衝突したら、別の PR が同じ文書を動かしています。衝突したファイルは基準 branch の版を採り、rebase を終えてから、その profile と variant で `regenerate-goldens` を再実行してください。JSON を手で併合してはいけません。

正準の方針は `AGENTS.md` の「Canonical patient profile goldens (AD-66)」の規則 1〜3 を参照してください。

## 回帰テストの実行

```bash
# すべての profile の回帰を実行
pytest -m regression -q

# 1 つの profile だけ実行
pytest -m regression -k jp_inpatient_bacterial_pneumonia -q

# 失敗時に差分を詳しく表示
pytest -m regression -q -s
```

回帰テストはマーカーによる opt-in で、通常の `pytest` では実行されません (LLM のコストと subprocess の遅延を考慮)。

## 関連

- 設計記録 (アーカイブ): `docs/history/specs-archive/2026-07-03-tier1-3-alpha-min-2c-fixture-library-design.md`
- ADR: [`docs/architecture/`](../../../docs/architecture/README.ja.md) の AD-66
- 規則: `AGENTS.md` の「Canonical patient profile goldens (AD-66)」

英語版: [`README.md`](README.md)。
