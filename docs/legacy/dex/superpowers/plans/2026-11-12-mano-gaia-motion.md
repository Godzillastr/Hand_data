# MANO Motion to Gaia Video

**Goal:** Read a published continuous MANO right-hand sequence, drive GaiaHand frame by frame, and export an MP4 containing both moving meshes.

**Architecture:** Add a validated motion loader and batched MANO forward computation, then run the existing Gaia Position optimizer sequentially. Add a dynamic SAPIEN renderer and a separate offline CLI; preserve the static demo.

## Tasks

- [x] Add failing tests for InterHand mean-relative pose loading, sequence boundaries, missing frames, canonical NPZ round trips and invalid inputs.
- [x] Implement `example/common/mano_motion.py`: load InterHand annotations plus sequence metadata, or normalized NPZ; keep original frame numbers and timing. Select a single contiguous right-hand run, never join different recordings. Normalize model input in metres with explicit pose mean semantics.
- [x] Test real batched MANO geometry and sequential Gaia retargeting using the local MANO model. Validate finite moving output, URDF limits and mimic joints. Keep wrist fixed in both displays.
- [x] Implement `example/rendering/render_mano_motion.py` using SAPIEN CPU-fed triangle meshes, one mesh per frame with cleanup, and a checked OpenCV MP4 writer. Preserve fps and write one frame per input sample; optionally show viewer.
- [x] Implement `example/offline/retarget_mano_sequence.py` with input/model paths, InterHand metadata selection, frame limit, scale, smoothing, MP4 and trajectory paths. Help and numerical-only mode must not initialize SAPIEN.
- [x] Obtain a small public recorded MANO sample, record provenance locally, render and inspect beginning/middle/end frames, and verify changing MANO/Gaia pixels and exact video duration/frame count.
- [x] Document a ready-to-run local command, source download and pose conventions. Run the new tests and selected existing regressions.

## Input and behavior

- Normalized NPZ: `poses (N,48)` in radians; `betas (10,)` or `(N,10)`; `fps` positive; `flat_hand_mean` boolean (false for InterHand); optional increasing integer `frame_indices` for source provenance. Normalized sequences must contain a single contiguous run.
- InterHand JSON: `capture -> frame -> right -> pose/shape/trans`; pair with `_data.json` (`images` containing capture, seq_name and frame_idx) or `_joint_3d.json` (`capture -> frame -> seq`) to enforce sequence boundaries. InterHand poses are mean-relative, so use `flat_hand_mean=False`. Missing right-hand fits or missing frame IDs split the run.
- Fixed wrist: discard global pose and translation only for rendering/retargeting; retain complete source poses in the normalized NPZ. Reuse the established proper rotation `(-MANO_y, MANO_z, -MANO_x)` for both meshes and targets.
- Default extraction: longest available contiguous right-hand run, up to 180 frames at 30 fps. Explicit capture, sequence and start frame selectors are supported.
- Do not commit model data or downloaded motion data. Save input extracts and outputs under ignored `output/mano_demo/` with source/provenance metadata.

## Verification results

- Official InterHand sample: capture 0 / ROM07_RT_Finger_Occlusions, source frames 22360–22539.
- Downloaded prefixes: 8 MiB per file; provenance is stored next to the local NPZ.
- Full MP4 decoded successfully: 180 frames, 30 FPS, 6 seconds, 1000 × 650.
- Start/middle/end preview visually inspected; independent left/right image region changes confirmed.
- 180 robot poses satisfy URDF joint limits and mimic relations.
- Numerical/CLI/regression tests: 60 passed, 1 opt-in GPU test skipped in the sandbox.
- GPU integration test run separately with host GPU access: 1 passed.
- Python compilation and git diff whitespace checks passed.
