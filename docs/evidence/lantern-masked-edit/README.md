# Lantern masked-edit evidence

**Status: PARTIAL.** This case records a localized edit in an external image engine. The retained PNGs let another observer check the change boundary and the effect of gray prefill.

| Original | Masked edit | Masked edit with gray prefill |
| --- | --- | --- |
| ![Glowing brass lantern](lantern-256-16steps-blas-3.png) | ![Glass edit with a bright center](lantern-256-masked-glass.png) | ![Darker blue insert inside the same frame](lantern-256-masked-prefill.png) |

## Observation

Both edits used the same 256×256 source, 16,713-pixel glass mask, seed 42, guidance 7.5, and 12 active denoising steps on a 16-step schedule. The second edit started the masked region from RGB gray 48. The PNG metadata records the prompts and run settings.

| Run | Changed pixels inside | Changed pixels outside | Mean masked luma (0–255) |
| --- | ---: | ---: | ---: |
| Source | — | — | 226.17 |
| Original initialization | 15,317 | 0 | 220.10 |
| Gray prefill 48 | 16,713 | 0 | 106.54 |

The first edit left a bright center. The prefill made the region darker, but it reads as an opaque blue insert, and the retained light spill is still visible outside the mask. The capture establishes localized pixel changes and a lower average luma. A convincing unlit glass edit remains open.

## Recheck

The three PNG files retain the supplied bytes. [evidence.json](evidence.json) records their SHA-256 hashes, the mask polygon, and the measured results. The checkpoint digest was reported during the local setup. This check reads the captured PNGs and requires no checkpoint or model execution.

Run the verifier with Pillow 13 in the existing image-engine environment from the repository root.

    & 'D:\ImageEngine\reference-venv\Scripts\python.exe' 'docs/evidence/lantern-masked-edit/verify.py'

It recomputes the hashes, pixel counts, and weighted RGB luma from the captured files. Run origin and fresh generation are outside this check's scope. The receipt grants no acceptance, write, or execution authority.
