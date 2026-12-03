# Gaia mimic_retargeter_lab Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Run upstream Joint Angle, Hybrid and AKO against Gaia using the existing MANO motion, and export compatible trajectories and videos.

**Architecture:** Keep the upstream package at a recorded revision in an ignored local dependency directory, and put Gaia-specific model generation, registration and input/output adaptation in this repository. Run it in a separate Python 3.12 environment; exchange numeric NPZ files with the current MANO/SAPIEN environment. Preserve upstream algorithm implementations and record configuration and source revision in outputs.

**Tech Stack:** Python 3.12, MuJoCo/MJX, JAX, mimic_retargeter_lab; existing Python 3.10 MANO and SAPIEN pipeline.

## Global Constraints

- User selected the external Joint Angle / Hybrid / AKO integration scope.
- Preserve existing working tree changes and existing environments.
- Gaia right hand: 20 full joints, 16 independent, four distal mimic couplings.
- Match URDF kinematics and joint names; validate at multiple poses.
- Use explicitly identified link origins as landmarks; do not claim calibrated physical fingertip contact points.
- No replacement algorithms presented as upstream implementations.
- Store downloaded dependencies and generated results under ignored `output/`.
- Keep this integration's edits in the current checkout; `.git` is read-only and the current uncommitted layout is needed to run the examples.

### Task 1: Upstream feasibility and environment

- [x] Record source revision, requirements and actual method interfaces.
- [x] Create isolated local environment with only the required runtime dependencies.
- [x] Verify imports and CPU numeric execution before installing GPU extras.

### Task 2: Gaia model and method configurations

Files: `example/retargeting/mimic_model.py`, `tests/retargeting/test_mimic_model.py`.

- [x] Add tests for URDF/MuJoCo FK agreement, joint order, limits and coupling map.
- [x] Run tests and observe failure before implementing model conversion.
- [x] Generate fixed-wrist Gaia MJCF and a registered upstream hand class.
- [x] Derive per-method configurations from upstream documented schemas.
- [x] Verify all model tests with actual MuJoCo and Pinocchio.

### Task 3: Function and command interfaces

Files: `example/retargeting/mimic_backend.py`, `example/offline/retarget_mimic_gaia.py`, `tests/retargeting/test_mimic_backend.py`.

- [x] Test real pose changes, finite angles, limits, mimic consistency, state isolation and error handling before implementation.
- [x] Implement upstream factory integration and MANO-21 input adaptation.
- [x] Export trajectories with source version, method config, frame times and joint names.
- [x] Add a CLI that prepares MANO data, invokes the separate environment and optionally renders results.

### Task 4: Demonstration and documentation

Files: `docs/gaia_mimic_workflow.md`, `docs/retargeting_methods.md`, `example/README.md`.

- [x] Run all three methods on the actual InterHand sample; validate every frame.
- [x] Render dynamic results, verify frame counts/FPS and inspect representative frames.
- [x] Document setup, callable API, exact commands, observed limitations and upstream license/version.
- [x] Run relevant regression tests and inspect the final diff.

## Verification results

- Pinned upstream source and standalone runtime imported through the setup CLI.
- External runtime: `tests/retargeting`: 19 passed, one upstream JAXopt deprecation warning.
- Existing runtime: selected MANO, Gaia, rendering and adapter tests: 37 passed, 5 skipped (optional external dependencies), one warning.
- Five methods processed the same 180-frame InterHand clip at 30 FPS in strict mode: zero unsuccessful optimizer statuses.
- Every full-joint frame checked against original URDF limits and four mimic relations.
- Five MP4 files decoded as exactly 180 frames, 30 FPS, 1000×650; both image regions changed.
- Representative first/middle/last frames inspected in `output/mimic_gaia/preview.png`.
- Reports: `output/mimic_gaia/summary.csv`, `summary.json`, `verification.json`.
- `compileall` and `git diff --check` passed. Source changes stay in the user checkout; no branch, commit, merge or push performed.
