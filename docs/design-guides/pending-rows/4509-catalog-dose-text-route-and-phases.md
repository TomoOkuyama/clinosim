---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/order/dose_text.py` `parse_route(text, *, variant)` / `RouteVariant` / `split_loading_dose(dose_str)` / `first_phase(text)` / `stated_course_days(text)` | The route of a dose text by a named vocabulary (upper-cased), the loading and maintenance parts of a "X loading, then Y" text, the first phase of a "x<N> days, then ..." text, and the course length a text states (Issue #4509). |

## ja

| `clinosim/modules/order/dose_text.py` `parse_route(text, *, variant)` / `RouteVariant` / `split_loading_dose(dose_str)` / `first_phase(text)` / `stated_course_days(text)` | 用量テキストの投与経路を名前付き語彙で読む (大文字化)、「X loading, then Y」の負荷量と維持レジメン、「x<N> days, then ...」の第 1 相、テキストが示す投与期間 (Issue #4509)。 |
