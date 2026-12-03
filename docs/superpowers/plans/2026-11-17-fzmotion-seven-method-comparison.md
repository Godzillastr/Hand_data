# FZMotion seven-method comparison implementation plan

**Goal:** Read the same FZMotion session as `fzmotion_gaia_ako.py`, run the seven user-confirmed methods, and render a synchronized 2×4 comparison.

**Architecture:** A mimic-runtime orchestrator prepares a shared sampled recording and a single Gaia geometry/calibration. Isolated worker subprocesses run Joint Angle/Keyvector/DexPilot/Hybrid/AKO in the mimic environment and Position/Vector in the dex environment. A common MuJoCo FK evaluator and Matplotlib viewer render all saved outputs using identical axes and timestamps.

**Confirmed order:** FZMotion skeleton, Joint Angle, Position, Vector, Keyvector, DexPilot, Hybrid, AKO. `--methods` accepts these seven unique names in any display order. GeoRT is not included because a Gaia-trained model is not configured.

**Constraints:** Offline only; no SDK/hardware imports or original-data writes. Retain invalid frames as NaNs/status. Preserve actual sampled timestamps and frame IDs. Use the same proper palm alignment, fixed scale, metres/radians, joint names/limits/coupling map and distal mesh tip proxies for every method. Position/Vector use generated virtual-tip URDF links, scaling 1 on already-scaled inputs and disabled extra low-pass filtering; third-party algorithms remain unchanged. Report these common comparison settings explicitly.

### 1. Shared input and model

- [x] Add failing tests in `tests/retargeting/offline/test_fzmotion_comparison.py` for seven-method selection, schema/timestamps, invalid samples, common palm alignment, protected input/output and matching generated tip frames.
- [x] Implement `modules/retargeting/fzmotion_comparison.py`: prepare and save `input.npz`, `manifest.json`, `model/right_hand.xml` and a derived URDF with fixed tip frames. Reuse the FZMotion loader/sampler and Gaia MJCF builder. Record source/model hashes and quality.
- [x] Run targeted tests in the mimic environment; verify source unchanged.

### 2. Real solver workers and evaluation

- [x] Add a real-worker smoke test on a few recorded frames for all seven methods, checking output shape, bounds, mimic relations, timing and invalid rows.
- [x] Implement `modules/retargeting/fzmotion_comparison_worker.py`. Use existing mimic adapters and dex RetargetingConfig. Save per-method angles, controls, valid/status, solver status/time and actual configuration. Treat failed optimization as invalid and reset state; apply any requested common additional smoothing consistently.
- [x] Run separate configured interpreters, then evaluate all outputs using common MuJoCo tip positions/directions and pinch distances. Save `summary.csv/json` and metrics per method.

### 3. 2×4 figure, workflow and delivery

- [x] Add a headless figure test verifying eight axes, method order, shared frame selection, invalid-frame status and exported PNG; exercise the real CLI from outside the project.
- [x] Implement `modules/visualization/fzmotion_comparison.py`: left-top aligned/scaled human skeleton and seven Gaia meshes, identical limits/view, common time slider, play/pause/step/speed and synchronized camera. Support static PNG snapshots and replay of existing results.
- [x] Add `workflow/retargeting/fzmotion_gaia_compare.py` and caller-path support in the runtime launcher. Mirror session/unit/hand/space/fps/scale/max-frame options; add methods, snapshots, replay/show and dex-python override.
- [x] Document commands. Run the complete user recording, export first/middle/end comparison PNGs, visually inspect them, review code and run relevant regressions. Do not modify the user's notebooks or SDK sender.

Work in the authorized Hand_data workspace; the parent Git index still predates the directory move, so do not commit or create a worktree from that unrelated migration state.
