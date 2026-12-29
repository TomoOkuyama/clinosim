# バージョニングとリリース

clinosim の SemVer scope は generic SemVer のモジュール境界ではなく
**CIF ↔ narrative-CIF 整合性** に anchoring している。正準ルールは
[`CHANGELOG.md`](../development/changelog.ja.md) 冒頭「Versioning policy
(from v0.4.0 onward)」が持つ。要約:

- **MAJOR** — Python API 破壊 (import path、public 関数シグネチャ、
  scripted 利用者を壊す CLI オプション削除等)。
- **MINOR** — CIF ↔ narrative-CIF 整合性を破壊する変更
  (CIF schema 変更、narrative-CIF drift、CIF 構造 field を伴う新規
  resource type 等)。同 seed でもバイト単位で出力が変わり得る。
- **PATCH** — CIF ↔ narrative-CIF 整合性を保つ変更
  (FHIR-emit-only 修正、locale 表示訂正、CIF / narrative-CIF 構造
  field に触れないデータ品質訂正を含む)。

完全なポリシーと各リリースの判断理由は `CHANGELOG.md` を参照。

## リリース番号がデータに意味すること

clinosim の出力で学習・評価・テストをするなら、バージョン番号は「何が動きうるか」を示します。上の規則をデータ利用者の目で読むと次のとおりです。

| リリース | 手元のデータで変わりうるもの | すること |
|---|---|---|
| **PATCH** (例: 0.7.4 から 0.7.5) | FHIR の内容。emit の修正、表示名やロケールの修正、CIF の構造にも narrative の構造フィールドにも触れないデータ品質の修正。CIF のレコードの形と CIF-narrative の整合は保たれます。同じオプションでも、修正がどの患者にも波及しうるため、レコードが変わることはあります。 | 依存するデータセットを作り直す。使っているコードとフィールドの確認をやり直す。 |
| **MINOR** (例: 0.7 から 0.8) | CIF。スキーマ変更、narrative-CIF のずれ、構造フィールドを CIF 経由で持つ新しいリソース種別。同じ seed でもバイト単位で変わりえます。読み手を壊しうる CIF の形の変更では `cif_schema_version` も変わります。 | 変更履歴で CIF とリソースの変更を読む。異なる MINOR バージョンで作ったファイルを 1 つのデータセットに混ぜない。 |
| **MAJOR** | データそのものではなく Python API と CLI。 | 自分のスクリプトを確認する。 |

どの場合も「同じデータ」とは、同じバージョンと同じオプションのことです ([データを使うときの手引き](../reference/using-the-data.ja.md#決定性-同じデータとは何か))。実験記録には PATCH まで含めた正確なバージョンと narrative のバージョンを残してください。リリースのファイル (sdist と wheel) はタグ名で命名されます。

## リリース切り出し

Version は 1 箇所に集約: `clinosim/__init__.py::__version__`。
`pyproject.toml` は動的に読み込む (`[tool.hatch.version]`) ので、
PyPI メタデータ / `pip show clinosim` /
`import clinosim; print(clinosim.__version__)` は drift しない。

```bash
# 1. version を bump し changelog を更新
$EDITOR clinosim/__init__.py       # 例: __version__ = "0.3.0"
$EDITOR CHANGELOG.md               # [Unreleased] エントリを [0.3.0] - YYYY-MM-DD の下に移動

# 2. ブランチで commit し、pull request で merge する
#    (master は直接 push を受け付けない)
git switch -c release/v0.3.0
git add clinosim/__init__.py CHANGELOG.md
git commit --signoff -m "release: v0.3.0"
git push -u origin release/v0.3.0      # pull request を開き、CI を待って merge

# 3. merge されたコミットに tag を付ける
git switch master && git pull --ff-only
git tag -a v0.3.0 -m "clinosim v0.3.0"
git push origin v0.3.0

# 4. release ワークフローが自動発火:
#    - sdist + wheel をビルド
#    - twine でメタデータ check
#    - wheel + sdist 付きの GitHub Release を作成 (データセットのファイルは付けない)
#    - wheel + sdist を PyPI に公開 (Trusted Publishing / OIDC)
```

tag が `clinosim.__version__` と一致しないとワークフローはリリースを拒否し、リリースノートは `CHANGELOG.md` から自動抽出する。tag を打つ前に行う確認は[リリースチェックリスト](../development/release-checklist.ja.md)に、PyPI の初回設定は [clinosim を PyPI に公開](../development/publishing-to-pypi.ja.md) にある。

## Changelog

完全な履歴: [Changelog](../development/changelog.ja.md)。
