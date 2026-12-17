# Character hand-anatomy review — 17 December 2026

## Decision summary

- **Mint/EvonX scientist, educator and violinist:** rejected by creator review. The rendered hands look distorted; the most visible problems are the educator's book grip and the violinist's instrument/bow grip. Keep all three non-production.
- **Ara 3D Gen:** promising replacement source for hand geometry and hand animation, but only a preliminary pass. The scientist, jazz singer and formal-professional proxy were generated and rendered from real GLBs. The inspected close-ups show a distinct palm, separated fingers and thumb, and no obvious finger fusion in the sampled gestures. This is not yet final creator approval.
- **No new model was added to the Character Library or production renderer.**

## Why the previous candidates failed

The Mint/EvonX GLBs passed their original technical checks (GLB structure, skin weights, basic clips and file-size limits), but this did not assess the visual shape of the hands. Direct review of the workflow renders found the hand silhouettes distorted. The musician model also has a fused mesh and weak prop/hand attachment evidence. The creator's visual rejection overrides the technical checks.

The manifest records `hand_review.status: rejected` for all three Mint/EvonX candidates, with this report as the evidence reference.

## Replacement source assessed: Ara 3D Gen

- Repository: https://github.com/olatunde85/3d-gen
- Builder: https://ara3dgen.com
- Rigging documentation: https://ara3dgen.com/docs/rigging/
- Export documentation: https://ara3dgen.com/docs/exporting/
- Source code licence: MIT. The repository's asset licence file identifies the MakeHuman-derived base character data, skeleton, weights and listed clothing/hair assets as CC0 1.0. Re-check the exact generated assets and any selected motion-source requirements before redistributing a final GLB.
- The documented game rig has 65 bones including fingers; the full MakeHuman rig has 163 bones including face. The exported samples inspected here had 69–70 skin joints.

### Sample exports

All files were generated with the Ara CLI, `--formats glb`, and `--detail medium` or `--detail low`. They are kept only in the temporary review workspace and are not committed.

| Sample | Role represented | Medium export | Low export | Low-detail triangles |
|---|---|---:|---:|---:|
| The Lab Scientist | Scientist | 7,745,288 bytes | 6,857,072 bytes | 39,408 |
| The Jazz Singer | Musician proxy | 7,426,164 bytes | 6,414,676 bytes | 54,746 |
| The Corporate High-Flier | Educator/professional proxy | 7,330,824 bytes | 6,413,268 bytes | 43,156 |

The source model exports are all one mesh and one skin; the scientist and jazz singer have 69 joints, and the corporate professional has 70. The low-detail version still exceeds the 4 MiB budget in all three samples. The scientist low-detail file meets the 40,000-triangle limit, but its file size still fails; the other two fail both limits.

### Hand-rig inspection

Each exported sample had a named `LeftHand` and `RightHand`, with four bones for each of the five digits on each hand: thumb, index, middle, ring and pinky. This gives 40 digit joints per character. All 30 deforming segments (three per digit, ten digits) had direct skin-weight coverage; the remaining terminal joint per digit acts as a tip joint and was not directly vertex-weighted. The inspected animation set contained channels targeting all 40 digit joints. This is structural evidence only; it does not certify every clip independently.

### Direct visual inspection

Actual Three.js renders of the exported GLBs were inspected at 1200×1000, with close-up crops of both hands. The six inspected crops are collected in [`assets/ARA-HAND-REVIEW.jpg`](assets/ARA-HAND-REVIEW.jpg):

![Ara 3D Gen scientist, educator proxy and musician proxy hand close-ups](assets/ARA-HAND-REVIEW.jpg)

- **Scientist:** both hands in `Talk with gestures` at 1.8 seconds. The palms are visible, the fingers are individually separated and the thumb is distinct. No obvious finger merging or collapsed geometry was visible in these sampled poses.
- **Musician proxy (Jazz Singer):** both hands in `Talk with gestures` at 1.8 seconds. Open-hand gestures have separated fingers and plausible hand silhouettes. This is not a violinist and no violin/bow grip was tested.
- **Educator proxy (Corporate High-Flier):** left and right hands in `Write on the board` at 1.8 seconds. The left hand forms a marker-like grip; the right hand makes a curled pointing gesture. Finger separation remains visible. The model is a corporate-suit professional, not a final school educator design.

The close-up result is materially better than the Mint/EvonX candidates, but the samples still require creator review in the actual portrait composition and final selected poses.

## New mandatory production admission rule

Every non-fixture supporting-character manifest entry must contain:

```json
{
  "hand_review": {
    "status": "pending",
    "reference": "HAND-QUALITY-REVIEW.md#candidate-review"
  }
}
```

Allowed hand-review statuses are `pending`, `approved` and `rejected`. The production picker and manifest validator must refuse production selection unless:

1. `status` is `reviewed` and `production_selectable` is `true`;
2. the complete-scene `visual_review` is explicitly approved with a non-empty reference; and
3. `hand_review.status` is `approved` with a non-empty evidence reference.

A rig with finger joints, a high vertex-weight count, or a passing CI run is not a substitute for direct visual inspection. Review must include palms, all five digits, thumb separation, wrist connection and deformations across at least two useful poses per hand. Instrument roles need an additional prop-grip/contact review.

## Next technical work before candidate admission

1. Produce a genuine educator design and a violinist design from the Ara source, not generic proxies.
2. For the violinist, build or attach separate violin and bow props and inspect the left-hand fingerboard grip and right-hand bow grip across the motion.
3. Test skin-preserving GLB optimization and texture downscaling to meet both 4 MiB and 40,000 triangles without collapsing hand detail, losing finger weights or breaking clips.
4. Re-open optimized GLBs in Three.js and repeat front, side and close-up hand renders.
5. Only then add them as review-only entries; production promotion requires a separate creator-approved complete-scene review and hand-anatomy reference.

No production catalog, production picker, Stagecraft renderer, presenter rig, object library, daily batch workflow or publisher was modified by this hand review.
