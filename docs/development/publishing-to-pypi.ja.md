# clinosim を PyPI に公開

release ワークフロー (`.github/workflows/release.yml`) は各
`v*.*.*` タグ push で発火し、wheel + sdist をビルドして GitHub
Release を作成し、同じジョブ内で wheel + sdist を PyPI にアップロード
します。

## PyPI Trusted Publishing (OIDC)

PyPI アップロードは Trusted Publishing を使います。GitHub OIDC で
ワークフローを直接 PyPI に対して認証するので、long-lived token を
リポジトリに保管しません。trusted publisher は
<https://pypi.org/manage/project/clinosim/settings/publishing/> に
以下で登録済み:

- PyPI Project name: `clinosim`
- Owner: `TomoOkuyama`
- Repository name: `clinosim`
- Workflow name: `release.yml`
- Environment name: `release`

`release.yml` では `release` ジョブが `release` environment で動作し
`id-token: write` を持ちます。アップロードは
`Publish to PyPI (Trusted Publishing / OIDC)` step
(`pypa/gh-action-pypi-publish@release/v1`、`packages-dir: dist/`) が
行います。ジョブの environment 名と PyPI 側の登録が一致しないと、PyPI
は token 交換を拒否します。

## リリースを切る

先に [リリース前チェックリスト](release-checklist.ja.md) を完了すること。タグの push 前にすべての項目が必須です。

1. `clinosim/__init__.py::__version__` を bump (例: `0.2.0 → 0.3.0`)
2. `CHANGELOG.md` の `## [Unreleased]` 内容を新しい
   `## [X.Y.Z] - YYYY-MM-DD` 見出しの下に移動
3. ブランチで commit し (`git commit --signoff -am "release: vX.Y.Z"`)、pull request を開いて CI が通ったら merge する。master は直接 push を受け付けない
4. merge されたコミットで `git tag -a vX.Y.Z -m "clinosim vX.Y.Z"` +
   `git push origin vX.Y.Z`
5. `release.yml` がタグ push で発火し以下を実行:
   - `tag == clinosim.__version__` を検証 (不一致は拒否)
   - sdist + wheel をビルドし `twine check`
   - sdist / wheel を添付し、CHANGELOG エントリを notes として GitHub Release
     を公開する。データセットプリセットとコードカタログは添付しない。他の組織が
     権利を持つ内容を含み、それは同梱ではなく取得するものなので、利用者が
     `clinosim terminology fetch` を実行して自分でデータを生成する
   - sdist + wheel を PyPI に公開
   - `dist/*` を workflow artifact としてアップロード (90 日保持)

## Roll-forward-only

PyPI は同一バージョンの再公開を許可しません。バグ入りリリースが出
たら、patch バージョンを bump して再切り出し。同一バージョン番号を
削除+再アップロードしてはいけない。

## 関連ワークフロー

- `nightly.yml` — master に対する reproducibility gate。リリース
  切り出し前に手動実行 (`workflow_dispatch`) して、前回 nightly から
  の silent determinism drift を検出する。
- `jp-clins-lab-compliance-gate.yml` — JP-CLINS lab と JP Core narrow の不変条件 check。
  タグ push の前に release commit で green である必要あり。
