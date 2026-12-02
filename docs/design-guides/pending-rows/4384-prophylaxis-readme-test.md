---
target: clinosim/modules/prophylaxis/README.md
section: "## Testing"
section_ja: "## テスト"
kind: paragraph
---

## en

`tests/unit/modules/prophylaxis/test_bleed_hold_ends_prophylaxis_4384.py` covers the bleed hold that ends the prophylaxis: a renal dose change after the hold starts no order, a hold before the prophylaxis would start leaves it unordered (US and JP drugs), and an admission hold or a hold of another drug changes nothing.

## ja

`tests/unit/modules/prophylaxis/test_bleed_hold_ends_prophylaxis_4384.py` は、予防投与を終わらせる出血の保留をカバーする: 保留後の腎機能による用量変更はオーダーを開始しない、予防投与の開始前の保留ではオーダーされない (US と JP の薬)、入院時保留や他の薬の保留は何も変えない。
