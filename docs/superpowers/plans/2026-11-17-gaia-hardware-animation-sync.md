# Gaia Hardware / Animation Sync Implementation Plan

> Execute inline with superpowers:executing-plans; request independent read-only review before delivery.

**Goal:** One entry point mechanically homes Gaia while the screen is frozen, then synchronizes saved AKO commands and the existing two-panel animation.

**Architecture:** A mimic-runtime GUI coordinates a capture-runtime hardware worker over an inherited local socket. Both processes use one future `time.monotonic()` start. Hardware lifecycle and all homing definitions/calls reside in designated cells of a new notebook; scheduling and IPC are reusable Python modules.

**Tech Stack:** Python standard-library subprocess/socket/threading, NumPy, existing HandSDK, MuJoCo/Matplotlib viewer. No dependency installation.

## Constraints

Preserve original notebook/sender and recording. Never operate hardware during development. Default mechanical-zero wait is the inspected notebook's actual 10 s; completion is a fixed wait, not measured home feedback. End with explicit notebook software zero, wait 2 s, disable and close; cleanup errors cannot silently replace playback errors. Offline mode must not import SDK. Parent Git index predates the directory move: work directly in authorized workspace without commits or a migration-derived worktree.

### Task 1: Validated shared scheduler and notebook lifecycle

Files: create `modules/retargeting/gaia_sync.py`, `modules/retargeting/gaia_sync_worker.py`, `notebooks/replay_gaia_ako_sync.ipynb`, `tests/hdx/test_gaia_sync.py`.

- [x] Write tests that load designated notebook definition cells and run their real lifecycle against a fake hand/clock. Assert 10 s home wait plus .5 s LPF and 3 s enable wait before ready; no position before shared start; source endpoint and invalid rows preserved; SDK order/arguments checked; cancel/failure still software-zero/disable/close.
- [x] Run `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 ../.venvs/mimic/bin/python -m pytest tests/hdx/test_gaia_sync.py -q`; confirm missing implementation failure.
- [x] Implement `load_sync_trajectory(path)` using existing sender validation plus exact agreement between 16 controls and rendered 20 angles. Implement `replay_synchronized(hand, trajectory, started, channel, *, clock, sleep)` using absolute deadlines, cancellation checks and newest-due valid frame selection. Save frame messages only after successful send, with sampled index/source frame and actual lateness.
- [x] Implement notebook `hand_mechanical_zero(hand, wait, ...)` with unchanged frame, and `run_hardware_sync(options, channel, ...)` owning connect → home → LPF/enable → ready → start → replay → software zero/disable/close. A loader executes only unique project-owned tagged definition and entry cells; worker obtains its socket from an inherited FD. No arbitrary user notebook path option.
- [x] Run scheduler/lifecycle tests and selected existing position-only sender regressions.

### Task 2: Process coordination and frozen external viewer

Files: extend `modules/retargeting/gaia_sync.py`; create `modules/visualization/gaia_sync.py`, `workflow/retargeting/fzmotion_gaia_sync.py`; modify `workflow/_runner.py`; extend tests.

- [x] Add tests for IPC ready/start, dry-run and runtime boundary, outside-root help/path forwarding, worker disconnect/cancel, and a headless real viewer that cannot advance using its own controls before readiness.
- [x] Add `SyncSession` coordinating local sockets and a subprocess with a dedicated inherited channel (SDK stdout remains logs). No trajectory starts until hardware ready; future start + process deadline validation prevent starting late. Record atomic progress/result JSON in a separate run log folder. Parent requests cancel on GUI close/Ctrl-C and waits through the documented home/cleanup budget before a last-resort termination.
- [x] Add `SynchronizedView` using existing meshes and `TrajectoryView` with play/seek/speed disabled, a preparation stage/status label. GUI timer consumes progress, selects only the last successfully commanded pose, keeps initial frame during preparation, and freezes at end while hardware resets. First draw occurs before opening hardware. Start once automatically after display and ready barrier; no independent animation clock.
- [x] Expose `--output`, `--hardware-python`, `--port`, `--home-wait`, `--start-delay`, `--log-dir`, `--dry-run`, `--demo`, `--python`. Demo uses the identical worker/notebook/scheduler against a virtual hand with a conspicuous no-hardware label and shortened preparation, including a headless execution option for integration checks.
- [x] Run focused GUI/IPC tests and an actual cross-runtime offline demo of the user recording.

### Task 3: Review, regression and delivery

Files: `workflow/retargeting/README.md`, implementation verification note, this checklist.

- [x] Document live command, dry-run, demo, serial ownership, 10 s fixed home wait and distinction between command/display synchronization and measured actuator motion.
- [x] Request independent read-only review of cancellation, lifecycle, timing and runtime isolation. Resolve important issues and rerun relevant tests.
- [x] Run real-recording dry-run, headless cross-runtime demo and final regression suite. Record counts/results, hashes proving original notebook/sender/input unchanged, and GUI/hardware validation limits.
