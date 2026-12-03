# FZMotion Gaia AKO Implementation Plan

> **For agentic workers:** Execute inline using superpowers:executing-plans, with TDD and verification-before-completion. User has already requested implementation of the discussed design.

**Goal:** Retarget saved FZMotion right-hand skeletons to Gaia right-hand joint trajectories with existing AKO.

**Architecture:** Separate the FZMotion observation adapter, offline pipeline/CLI and trajectory preview. Reuse existing FZMotion compatibility geometry, mimic solver, trajectory serializer and runtime launcher.

**Tech Stack:** Python, NumPy/SciPy, existing mimic JAX/MuJoCo backend, Matplotlib.

## Global constraints

- Original captures and third-party source stay unchanged; no device connections.
- Units are explicit; preserve actual source and receipt timing.
- Invalid observations/solver states export NaN angles; no fabricated keypoints.
- Current parent Git checkout has an uncommitted directory migration and its metadata lies outside the writable workspace. Work only in the authorized Hand_data directory; do not create a worktree from the obsolete index or commit unrelated migration files.

### Task 1: FZMotion geometry adapter

Files: create `modules/retargeting/fzmotion_hand.py`, `tests/hdx/test_fzmotion_gaia.py`.

Interfaces: `extract_hand(data, unit, name='RightHandSys0', space=None) -> dict` with metre-valued wrist-local `(21,3)` points, node confidence/provenance and inferred structural node IDs. `load_hand_session(session, unit=None, name=..., space=None) -> dict` preserves each frame/status and time.

- [x] Write tests using the existing recorded hand fixture, independently verified marker coordinates and a rigid transform. Check unknown units, wrong side, missing tip and duplicate bones.
- [x] Run `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 ../.venvs/mimic/bin/python -m pytest tests/hdx/test_fzmotion_gaia.py -q` and confirm missing adapter failures.
- [x] Implement canonical node mapping, existing compatibility adapter, explicit confidence rules and root-local conversion. Require finite nonzero quaternion and finite geometry.
- [x] Run tests and existing `tests/hdx/test_real_hand_compat.py`.

### Task 2: AKO pipeline and workflow

Files: create `modules/retargeting/fzmotion_gaia.py`, `workflow/retargeting/fzmotion_gaia.py`; update `workflow/_runner.py`.

Interfaces: `retarget_recording(recording, output, fps=20, scale=None, max_frames=None, smooth=1) -> dict`; `main(argv=None) -> int`.

- [x] Add tests for sampling original timestamps, no overwrite/source writes, inspect without units/JAX and a real AKO integration with invalid observations.
- [x] Run targeted tests to confirm failure before implementation.
- [x] Compute fixed palm scale against the actual Gaia neutral landmarks; pass explicitly to existing AKO. Catch invalid frames/solver failures and reset state. Save valid-only pickle plus complete NPZ/CSV and manifest with source hashes/provenance.
- [x] Add runtime-aware launcher; resolve session/output/preview paths in caller directory. Check help and inspect from `/tmp`.
- [x] Run targeted tests and a short real-recording trial with a clearly recorded unit assumption if the unit is not yet confirmed.

### Task 3: Preview, docs and verification

Files: create `modules/visualization/fzmotion_gaia.py`; update `workflow/retargeting/README.md`, `README.md`, `docs/data_formats.md`.

Interfaces: `show_trajectory(output, preview=None)` reads saved files and uses actual timestamps for playback.

- [x] Add a headless preview test that exports a nonempty PNG from the real integration output.
- [x] Render Gaia MJCF mesh envelopes with MuJoCo FK and show aligned source skeleton, target tips and invalid status. Add play/pause/time/speed controls.
- [x] Document exact inspect/fit/replay commands and unit/scale/quality caveats.
- [x] Run new and related existing tests, inspect the trial manifest and PNG, verify source SHA256 unchanged and run CLI checks. Update plan checkboxes to reflect actual results.

## Completion evidence

Executed inline in the authorized Hand_data workspace. User confirmed mm. Final feature/mimic regression: 48 passed. Additional protocol/geometry regressions: 43 passed, 9 unrelated network/end-to-end cases deselected. Final recording: 212 sampled / 204 valid / 8 invalid observations; unchanged source hash, exact timestamps, limits and coupling verified. See `docs/implementation/2026-11-17-fzmotion-gaia-ako.md` for commands, metrics and environment limitations. Independent review issues were reproduced, fixed and re-reviewed.
