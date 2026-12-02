---
target: docs/design-guides/code-mapping-and-localization-spec.md
section: "### 4.3 Free-text names (`clinosim.locale.free_text`)"
section_ja: "### 4.3 自由文字列の名称 (`clinosim.locale.free_text`)"
kind: row
---

## en

| `localize_dose_text(text, lang)`, interval tokens | every interval token (`q<N>h`, `q<N>-<M>h`) written in a protocol dose text or renal adjustment under a `japan` key of a reference-data tree has a `med_terms.yaml` entry with a `ja` slot (`q24h` reads `24時間毎`), and a clause that is not a term (`monitor levels`) has a whole `dose_phrases` entry, so no ASCII interval token survives in a localized JP dose. Guard `tests/unit/locale/test_jp_interval_tokens_4395.py` (Issue #4395) | the dose text in `lang`; English keeps the text |

## ja

| `localize_dose_text(text, lang)`、投与間隔トークン | reference-data の `japan` キー配下のプロトコル用量文・腎調整文に書かれるすべての間隔トークン (`q<N>h`、`q<N>-<M>h`) は `med_terms.yaml` に `ja` スロット付きの項目を持ち (`q24h` は `24時間毎`)、語ではない句 (`monitor levels`) は `dose_phrases` に文全体の項目を持つ。これにより、ローカライズ後の JP 用量に ASCII の間隔トークンが残らない。ガード `tests/unit/locale/test_jp_interval_tokens_4395.py` (Issue #4395) | `lang` での用量文。英語はテキストをそのまま保持 |
