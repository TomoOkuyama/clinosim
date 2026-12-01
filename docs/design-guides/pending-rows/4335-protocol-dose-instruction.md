---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 4. Administrations"
section_ja: "## 4. 投与"
kind: row
---

## en

| Every medication order a protocol places states a dose amount or rate, or a dose instruction (Issue #4335). A `drugs.first_line` entry or an `order_protocols.admission_orders.supportive` line whose dose is not an amount (a topical application, a titrated fluid) carries `dose_text: {en, ja}`, which the order records as `dose_text_en` / `dose_text_ja`, every administration records as its dose (`no_amount_dose_text`) and the FHIR dosage text states; the English text has a `dose_phrases` entry whose Japanese is the order's Japanese, so a JP administration reads the same instruction as its order. Silver sulfadiazine states the label application (US: about 1/16 inch twice daily, within the label's once to twice daily; JP: about 2-3 mm once daily, Geben Cream 1% insert); the trauma and alcohol withdrawal saline lines state their authored instruction (no source read); the electrical injury protocol orders no sodium bicarbonate for urine alkalinization (AAST 2022 consensus: not recommended for prevention of AKI in rhabdomyolysis). | `modules/order/engine.py::protocol_medication_orders`, `place_admission_orders`; data `modules/disease/reference_data/industrial_burn_severe.yaml`, `electrical_injury.yaml`, `traffic_accident_severe.yaml`, `fall_from_height.yaml`, `alcohol_withdrawal.yaml`, `locale/shared/clinosim-procedure-phrase.yaml` | `tests/unit/modules/order/test_protocol_dose_instruction_4335.py` |

## ja

| プロトコルが出すすべての薬剤オーダーは、用量か速度、または用量指示を示す (Issue #4335)。用量が量でない `drugs.first_line` の項目や `order_protocols.admission_orders.supportive` の行 (外用の塗布、速度を調整する輸液) は `dose_text: {en, ja}` を持ち、オーダーはそれを `dose_text_en` / `dose_text_ja` に記録し、各投与記録は用量として記録し (`no_amount_dose_text`)、FHIR の用法テキストもそれを示す。英語の指示には `dose_phrases` の項目があり、その日本語はオーダーの日本語と同じなので、JP の投与記録はオーダーと同じ指示を示す。スルファジアジン銀は添付文書の塗布方法を示す (US: 約 1/16 インチの厚さで 1 日 2 回。添付文書の 1 日 1-2 回の範囲内。JP: ゲーベンクリーム1% の添付文書どおり約 2～3mm の厚さで 1 日 1 回)。外傷とアルコール離脱の生理食塩液の行は記載どおりの指示を示す (出典は読んでいない)。電撃傷のプロトコルは尿アルカリ化の炭酸水素ナトリウムを出さない (AAST 2022 コンセンサス: 横紋筋融解症の AKI 予防には推奨しない)。 | `modules/order/engine.py::protocol_medication_orders`、`place_admission_orders`。データ `modules/disease/reference_data/industrial_burn_severe.yaml`、`electrical_injury.yaml`、`traffic_accident_severe.yaml`、`fall_from_height.yaml`、`alcohol_withdrawal.yaml`、`locale/shared/clinosim-procedure-phrase.yaml` | `tests/unit/modules/order/test_protocol_dose_instruction_4335.py` |
