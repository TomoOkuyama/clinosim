---
target: docs/design-guides/naming-spec.md
section: "## 3. YAML"
section_ja: "## 3. YAML"
kind: row
---

## en

| A medication `route` (and `default_route`) is one of the route tokens of `clinosim/codes/route.py` (`CANONICAL_ROUTES`), written exactly: upper case, the abbreviation clinicians write where one is in use (`PO`, `IV`, `SC`, `IM`, `SL`, `PR`, `OPH`, `INH`, `NEB`, `IT`, `NG`), else the word (`TOPICAL`, `TRANSDERMAL`, `NASAL`). The record, the SNOMED map (`codes/data/snomed-maps.yaml`) and the translation table (`locale/shared/fhir_text_translations.yaml`) are keyed by the token, and every token has a Japanese text. Another spelling of a known route (lower case, or an alias such as `inhaled`) stops the load with the token to write. `ROUTE_ALIASES` holds the other spellings only for reading: the words the dose-text parser finds in a dose and the spellings of older records; `canonical_route()` resolves them. A new route is added to the SNOMED map with a code verified per code, or to `ROUTE_TEXT_ONLY_BY_DESIGN`, with its Japanese text (Issue #5367). | — | `route: INH`, not `inhaled`, `inhalation` or `INHALED`; `route: TOPICAL`, not `topical` | `validate_yaml_route_value` at load; `tests/unit/codes/test_route_tokens_5367.py` (every YAML file) |

## ja

| 投薬の `route`(と `default_route`)は `clinosim/codes/route.py` の経路トークン(`CANONICAL_ROUTES`)のいずれかを、そのままの綴りで書く。大文字で、臨床で使う略語があればその略語(`PO`、`IV`、`SC`、`IM`、`SL`、`PR`、`OPH`、`INH`、`NEB`、`IT`、`NG`)、なければ単語(`TOPICAL`、`TRANSDERMAL`、`NASAL`)。記録、SNOMED の対応表(`codes/data/snomed-maps.yaml`)、翻訳表(`locale/shared/fhir_text_translations.yaml`)はすべてこのトークンを鍵とし、どのトークンにも日本語の表記がある。既知の経路の別の綴り(小文字、`inhaled` のような別名)は読み込み時に止まり、書くべきトークンを示す。`ROUTE_ALIASES` は読み取り専用の別名表で、用量文の解析が拾う単語と過去の記録の綴りを持ち、`canonical_route()` がトークンに直す。新しい経路は、コードごとに確認した SNOMED コードとともに対応表へ、または `ROUTE_TEXT_ONLY_BY_DESIGN` へ、日本語の表記とあわせて追加する(Issue #5367)。 | — | `route: INH`。`inhaled`、`inhalation`、`INHALED` は不可。`route: TOPICAL`。`topical` は不可 | 読み込み時の `validate_yaml_route_value`、`tests/unit/codes/test_route_tokens_5367.py`(全 YAML ファイル) |
