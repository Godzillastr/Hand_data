# Live Tactile Trends Implementation Plan

> **For agentic workers:** Execute this focused change inline with a failing-test / implementation / verification cycle.

**Goal:** Extend the existing BLE-only viewer with five rolling mean-ADC curves below its heatmaps.

**Architecture:** Keep `FingertipArrays` and its BLE lifecycle. Append a timestamp and five means on valid `update_frame` calls, retain a bounded rolling history, and update five Matplotlib lines. WebAgg remains the interactive backend.

**Tech Stack:** Python, NumPy, Matplotlib, existing Bleak receiver, unittest.

## Global Constraints

- Default rolling window: 30 seconds; maximum retained points: 10000.
- No mocap, recording, offline loading or force conversion.
- Preserve `--name`, `--address`, `--vmax`, `--demo`, `--save`.
- Add `--history-seconds` accepting positive finite seconds.
- UI displays the latest frame at its existing refresh rate, not every BLE frame.

## Task 1: Test the live plots and bounded history

- [x] Create `tests/test_fingertip_arrays.py` loading the example with importlib, using real Agg figures.
- [x] Assert that `update_frame` on string values 0 through 44 yields means `[4, 13, 22, 31, 40]` and exact heatmap values.
- [x] Feed times 1, 30, 32 with a 30-second history and assert only 30 and 32 remain visible with limits 2 through 32.
- [x] Supply one frame followed by `None` through a test receiver and assert the second tick adds no curve point.
- [x] Assert bad frames leave prior curve values intact and invalid history durations are rejected.
- [x] Run `.venv-linux/bin/python -m unittest discover -s tests -p test_fingertip_arrays.py -v` and observe missing-trend failures.

## Task 2: Implement the plotting change

- [x] Extend `examples/fingertip_arrays_demo.py` with positive finite `history_seconds`, bounded deque history and five trend lines.
- [x] Keep the existing heatmaps above a mean-ADC time plot, using a larger figure and nonoverlapping colorbar/status positions.
- [x] Pass the tick timestamp to `update_frame(frame, now=None)` and append only after successful frame validation.
- [x] Add `--history-seconds`; use available Chinese fonts and label display sampling clearly.
- [x] Generate 30 seconds of explicitly synthetic samples for `--demo --save` so preview exercises curves.
- [x] Re-run focused tests and the existing combined replay tests.

## Task 3: Document and visually verify

- [x] Add Ubuntu live-view command and history option to README.
- [x] Export a simulation PNG with `--demo --save artifacts/live_tactile_preview.png`, inspect it, and fix any layout problems.
- [x] Run all tests once, inspect changes, and report the runnable command and hardware-validation limit.

## Verification result

46 tests passed. The existing ZeroMQ loopback tests required execution outside the network-restricted sandbox. The five new live-plot tests passed, the simulation PNG was visually checked, and a temporary WebAgg simulation server served its HTML page and rendered PNG successfully before being stopped. An independent read-only review found no actionable issues. Actual BLE hardware was not connected.
