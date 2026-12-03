# Gaia hardware and AKO animation synchronization

User approved the design in `docs/superpowers/specs/2026-11-17-gaia-hardware-animation-sync-design.md`.
Entry: `workflow/retargeting/fzmotion_gaia_sync.py`.

The mimic-runtime GUI is drawn frozen before starting the capture-runtime
hardware worker. A dedicated inherited local socket separates protocol from
SDK logs. After connection, manufacturer mechanical zero with a fixed 10 s
wait, LPF preparation and enable waiting, both processes use one future
`time.monotonic()` start. Commands retain saved timestamps, SDK joint ordering,
`speed=1, use_broadcast=True`, invalid-frame holding and overdue-frame skipping.
The rendered robot uses the last successfully sent command; rendering never
blocks hardware scheduling. Playback controls cannot advance animation alone.

All homing definitions and explicit lifecycle calls are in the new
`notebooks/replay_gaia_ako_sync.ipynb`. Only its designated definitions and entry
cells run in the worker. The existing notebook and position-only sender remain
unchanged. On normal completion or cancellation/error, the notebook attempts
software zero, waits 2 s, disables and closes. Cancel during mechanical homing
finishes the fixed wait before issuing a competing motion. The worker has a
separate process group so terminal Ctrl-C is coordinated through the parent.
Deferred home waits also handle direct KeyboardInterrupt. Coordinator errors
preserve later worker cleanup failures in the result log.

## Evidence

```bash
python3 workflow/retargeting/fzmotion_gaia_sync.py --dry-run
python3 workflow/retargeting/fzmotion_gaia_sync.py --demo --headless \
  --log-dir output/retargeting/sync_runs/20261117_verified_demo
```

The dry-run validates the complete saved recording without SDK import.
The actual cross-runtime virtual-hand run recorded:

- 204 sent frames, 8 invalid frames, 0 superseded/late frames skipped.
- Saved duration 11.566059435 s; observed scheduler duration 11.566208502 s.
- Maximum command lateness approximately 0.276 ms in this offline run.
- `state=finished`, no cleanup errors. These timings are virtual-hand results,
  not hardware measurements.

Artifacts: `output/retargeting/sync_runs/20261117_verified_demo/result.json`,
`events.jsonl`, `hardware.log`. Validated that all command events occur at or
after their shared absolute deadlines.

Regression commands:

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 MPLCONFIGDIR=/tmp/hand-data-matplotlib \
  ../.venvs/mimic/bin/python -m pytest tests/hdx/test_gaia_sync.py \
  tests/hdx/test_fzmotion_gaia.py tests/test_algorithm_layout.py \
  tests/retargeting/offline/test_fzmotion_comparison.py -q

PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 ../.venvs/mimic/bin/python -m pytest \
  tests/hdx/test_gaia_ako_sender.py -q \
  -k 'not mechanical_zero_function and not notebook_explicit and not software_zero_wait and not base_exception_interrupt'
```

Results: 41 passed (including 16 synchronization tests) and 15 passed,
4 deselected. Local socket tests require execution outside the filesystem
sandbox; their sandbox EPERM failures were rerun with approval. The four
excluded tests describe the original notebook's former six-second/automatic
finally behavior. That notebook currently waits 10 seconds and has the
automatic finally block commented out; it was intentionally preserved.
An exploratory sender run reproduced the existing six-second expectation
failure before the scoped passing run. Independent read-only review found and
verified fixes for Ctrl-C during homing and discarded cleanup errors, then
reported all 16 sync tests passing with no remaining important issues.
The final sync-only run after the invalid-frame display correction also passed
all 16 tests. Headless drawing emitted eight missing-CJK-glyph warnings from
the underlying viewer's intermediate original invalid-observation label; the
sync status uses English and explicitly marks INVALID. Frozen-home and
mid-playback renders were inspected for layout and frame/status labels.

Original file SHA-256 values, checked before and after:

- `notebooks/replay_gaia_ako.ipynb`: `c11e637e027d6ef251b9e9303db34ae8798e290ab3737b1e3136398b59e0fa40`
- `notebooks/replay_gaia_ako.py`: `03f025447f9b156f11f9005f0fb7c96f2ce7645dde9afb9046539c4ba80833c7`
- Source `mocap_raw.jsonl`: `5ca8a30051784460bcf2e04d3dd9a9698c6f8b4fa570b79c64b09b13e6ee903f`

No hardware SDK was imported and no physical device was connected or moved
during development. GUI rendering was verified headlessly; interactive desktop
playback and physical motor motion remain unmeasured. A fixed home wait cannot
prove mechanical-home completion; successful SDK sends cannot prove joint
arrival. This implementation synchronizes command/display timing, not measured
motor feedback.

## Live startup environment correction

The user's run `output/retargeting/sync_runs/20261117_212837_691969` failed
before connection with `No module named 'hand'`. The previous default capture
virtual environment does not contain HandSDK; virtual-hand demos did not catch
that environment mismatch. Module discovery verified that the installed SDK
belongs to `/home/dx/anaconda3/envs/GaiaHand/bin/python`.

Added a dedicated `python.hand` runtime entry for live hardware. Before any GUI
or worker startup, `resolve_hardware_python()` checks `find_spec('hand')` in the
selected interpreter without importing the SDK or touching serial devices.
`--dry-run` now includes interpreter, `sdk_available` and package origin.
Demo continues to use capture without requiring SDK. Explicit interpreter
overrides remain supported. Asynchronous worker failures now display their
specific reason both in the window and immediately in the terminal.

New regression cases cover finding SDK in the live interpreter, rejecting a
temporary SDK-free virtual environment, and surfacing worker errors. All three
were observed failing before the fix and passing afterward. The actual
dry-run now reports `sdk_available=true`; forcing the former capture default
reports an immediate actionable error. No live replay was launched to verify
this fix, so physical motion is still unmeasured.
Final scoped regression: 27 passed (`test_gaia_sync.py` plus
`test_algorithm_layout.py`), with the same eight underlying viewer font warnings.
Three local-socket tests initially hit sandbox EPERM and passed on the approved
outside-sandbox rerun. Independent read-only review confirmed runtime selection,
SDK-free discovery and error visibility. Original notebook/sender hashes stayed
unchanged.

## Screen-lag correction

User confirmed hardware leads the screen. Successful live run
`20261117_213439_096644` had 204 sends, no skipped valid commands and maximum
send lateness 0.264 ms. GUI message dequeue delays were median 120.7 ms,
95th percentile 238.8 ms, maximum 302.4 ms. Those are GUI handling delays,
not measured actuator/monitor latency.

Local profiling reproduced full figure redraw at mean 178.7 ms (plus roughly
9.6 ms geometry update) with 25,100 display triangles. The correction uses
cached static axes with dynamic-artist blitting, GUI polling every 10 ms and
rendering only when the selected frame/command or stage changes. A 128-vertex
display budget per mesh uses spatial sampling with axis extrema retained,
reducing this display to 2,328 triangles. The original MuJoCo model, FK,
joint angles, sender and homing code are unchanged. The ordinary standalone
viewer retains its default full mesh detail.

Tests observed the new redraw and mesh-budget regressions fail before the fix,
then verified changing rendered pixels without full figure redraw, unchanged
mesh bounds and identical FK/tip positions. Independent read-only checks
compared blitted buffers to full redraws at three camera orientations and two
resizes: zero differing channel values. Final sync + AKO + launcher regression:
41 passed, one upstream JAXopt warning.

Full virtual-hand replay with actual Agg drawing completed 204 sends over the
same 11.566059435 s recording. It recorded 208 display updates (including
explicit holds across invalid observations). Render time median 38.72 ms,
95th percentile 62.11 ms, maximum 72.82 ms. `display` events now record draw
submission timing and command age. Large command ages during trailing invalid
observations are intentional held poses, not new delayed commands. These are
offline measurements; real display compositing and motor arrival remain
unmeasured. No physical hand was operated during optimization.
