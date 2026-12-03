# Sparse Gaia Left Implementation Plan

> Inline execution in this session; numerical checks only. User has already scoped the result to offline display.

**Goal:** Save a reusable Python entry point that maps the specified eight left-hand points to a Gaia left-hand offline trajectory.

**Architecture:** Recording and calibration helpers + URDF kinematics and sparse AKO solver + setup/playback UI + CLI and documentation.

**Tech Stack:** Python 3.12, NumPy, SciPy, Matplotlib/Tk. No ROS or hardware transports.

## Global Constraints

- Read only original recordings and downloaded URDF/meshes.
- Require five-finger mapping and coordinate unit; never guess.
- Fit calibration once and retain it through playback.
- All robot angles follow left URDF names, limits and mimic constraints.
- State lack of observed finger orientations and incomplete joint recovery.

## Tasks

- [x] Write failing geometry/recording/URDF tests in `tests/test_gaia_retarget.py`; run with `python -m unittest discover -s tests -p test_gaia_retarget.py`.
- [x] Implement `sdk/gaia_retarget.py`: rigid local coordinates, one-time similarity, left URDF FK/Jacobian, sparse AKO loss and bounded solver; rerun geometry/solver tests.
- [x] Write CLI tests for mapping validation, output timestamps/angles and invalid frame behavior. Implement `examples/glove_gaia_retarget.py` and `examples/gaia_retarget_ui.py` for manual mapping and offline playback.
- [x] Verify real session structure without invented mapping; render a synthetic robot preview and exercise CLI help. Do not connect any device.
- [x] Document runnable commands in `GAIA_RETARGET.md`, dependencies in `requirements-retarget.txt`; review mathematical transforms, source protection, units and outputs.

No commits or repository restructuring are part of this task. Existing unrelated sibling changes are left untouched.

## Verification evidence

Ten offline tests pass: Kabsch invariance, frozen proper similarity, mapping validation, source preview protection, receipt timestamps, mimic/FK Jacobian, loss gradient, synthetic optimizer convergence, invalid-frame export and headless viewer seek. Native Tk mapping window opened/rendered and auto-closed without selecting or saving a mapping. Synthetic mesh preview is `artifacts/gaia_left_offline/synthetic_preview.png`; it is not a retargeting result for the user's recording. Session inspection reports 5920 frames and source SHA256 `5273531d32c3d3904a40473e9b71355c4b070b27bc2c15b1c0c0fcb9fffdaf19`.

Reviewer's partial review confirmed geometry formulas and tests; preview path protection finding was fixed. Malformed JSON/nonfinite/duplicate-ID input fails validation before generating output, whereas missing observations and bad rigid geometry in structurally valid frames produce explicit invalid output rows. Actual session trajectory remains dependent on user-confirmed finger mapping, units and calibration frame.
