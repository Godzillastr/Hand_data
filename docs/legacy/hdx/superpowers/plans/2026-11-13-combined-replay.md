# Combined Capture Replay Implementation Plan

**Goal:** Replay recorded paired scatter and tactile data in two synchronized desktop windows.

**Architecture:** One new replay entry point with a validated read-only loader, a testable playback clock, and two Matplotlib figures using a single GUI timer. TkAgg is for normal operation and Agg for exported previews.

**Tech Stack:** Existing Python 3.12, numpy, matplotlib and Tk; no ROS or device dependencies.

## Global constraints

- Only replay recorded paired.jsonl; no hardware connections and no writes to source data.
- Render exact saved marker IDs/XYZ and 45 ADC values. Missing paired markers clear the scatter.
- Show raw ADC, not uncalibrated physical force. Channel groups are 1–9, 10–18, 19–27, 28–36, 37–45.
- Use the saved glove monotonic timestamps for playback speed; keep both windows on the same selected record.
- Work in the user-requested directory; parent repository has no commits and project is untracked, so no worktree migration is possible.

## Tasks

- [x] Add `tests/test_combined_replay.py` with literal three-frame data, a missing mocap frame, variable timing, and expected ADC groups. Run it and observe the missing replay feature.
- [x] Implement `load_recording(path)`, `find_latest_session(root)` and `Playback` in `examples/glove_mocap_replay.py`; validate data and preserve exact frame selection.
- [x] Add clock behavior tests for seek/pause/rate/end and stepping equal-timestamp frames, then implement controls.
- [x] Test two-figure rendering, clearing missing markers, ADC updates and closing both figures. Implement `ReplayWindows` using public Matplotlib APIs.
- [x] Add CLI and minimal `requirements-replay.txt`, then verify real Tk window count and auto-cleanup using an external test timer.
- [x] Export two snapshots from the latest actual recording, inspect both, verify source hash unchanged, and run appropriate regression tests.
- [x] Review code and update README/COMBINED_CAPTURE.md with exact replay commands and controls.

## Verification result

41 tests passed in the full suite. The actual latest recording contains 8838 paired records spanning 48.46 seconds. Two native Tk windows opened, playback advanced, closing the tactile window also closed the scatter window, and the source SHA-256 stayed unchanged. Both standard and actual desktop-size PNGs were visually checked. Results: `artifacts/combined_replay_preview/validation.json`.
