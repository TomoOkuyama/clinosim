# `clinosim/modules/document/narrative/reference_data/`: これらのファイルの読み方

このディレクトリには `chief_complaint_variants.yaml` の 1 ファイルだけがあり、疾患ごとの主訴 (患者自身が受診理由を述べた言葉) の日本語の言い換えを収めています。診療文書データに共通の構造 (`metadata:` ブロック、言語マップ、プレースホルダ、ハッシュによる言い換えの選択、テキストとして編集する規則) は [`../../reference_data/README.ja.md`](../../reference_data/README.ja.md) にあります。用語は [`docs/reference/glossary.ja.md`](../../../../../docs/reference/glossary.ja.md) を参照してください。

言い換えは、単なる文字列 (常に使える) か、`text` と任意の条件を持つマップです。条件は `min_age` / `max_age` (年齢)、`onset_types` (acute 急性、subacute 亜急性、gradual 緩徐)、`onset_stated`、`encounter_types` です。疾患の最初の項目がその疾患の標準の主訴で、条件を持ちません。
