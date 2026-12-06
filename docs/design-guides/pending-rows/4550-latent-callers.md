---
target: clinosim/modules/longitudinal/README.md
section: "## Caller integration"
section_ja: "## caller 統合"
kind: item
---

## en

- `clinosim.modules.patient.activator.activate_patient` and `clinosim.modules.physiology.engine.ldl_latent_at` — read the BMI, SBP and LDL latents of the encounter year through `latent_at` (Issue #4550); the AR(1) step of a latent adds the `latent_effect` of the treatment events fired up to the previous year (the HbA1c fall after an SGLT2 inhibitor or basal insulin).

## ja

- `clinosim.modules.patient.activator.activate_patient` と `clinosim.modules.physiology.engine.ldl_latent_at` — 受診年の BMI、SBP、LDL の latent を `latent_at` で読む (Issue #4550)。latent の AR(1) step は、前年までに発火した治療 event の `latent_effect` (SGLT2 阻害薬・基礎インスリン追加後の HbA1c 低下) を加える。
