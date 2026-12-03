# FZMotion assets and hand replay implementation plan

> **For agentic workers:** Execute inline with superpowers:executing-plans. Use test-driven-development and verification-before-completion for each deliverable.

**Goal:** Record scatter markers, rigid bodies and FZMotion hand skeletons in both capture workflows and display the recorded assets in both mocap and combined replay.

**Architecture:** Extend the shared SDK decoder and recorder; retain existing marker fields and append raw, timestamped SDK packets. Add a device-independent skeleton geometry module for parent transforms, confidence filtering and quaternion axes, consumed by both offline loaders and the existing Matplotlib replay.

**Tech Stack:** Python, protobuf/ZeroMQ (capture), NumPy/Matplotlib (offline).

## Global constraints

- Preserve existing recordings and the marker/ADC CSV columns.
- Hands are `Frame.customSkeleton` entries with `Type == 1`; retain other skeleton types too.
- Keep SDK numbers unchanged; never infer measurement units.
- Record skeleton coordinate mode as unknown/world/local; require an explicit override for unknown-mode skeleton rendering.
- Relative mode composes parent rotations and offsets; world mode uses the received XYZ.
- Missing/untracked assets and nonpositive-confidence joints must not retain previous positions.
- Offline replay must not import BLE, ZeroMQ or protobuf.
- Work in the user-provided current directory; do not stage, revert or relocate the ongoing project migration.

## Task 1: Decode and persist all assets

Files: `modules/mocap/fzmotion.py`, `modules/mocap/receiver.py`, `modules/common/recorder.py`, `modules/common/capture.py`, `tests/hdx/test_mocap_assets.py`, `tests/hdx/test_combined_capture.py`.

- [x] Add real protobuf fixtures for rigid pose, skeleton hierarchy, hand type and angles; assert literal decoded values and unchanged marker behavior.
- [x] Verify the new tests fail against the old marker-only decoder.
- [x] Extend structured decoding, raw packet persistence, metadata, counts and capture validity. Preserve `paired.csv`; append separate asset CSV exports if useful for direct analysis.
- [x] Verify raw/paired records retain all assets, original packets can be reconstructed, and rigid-only/hand-only captures succeed while empty frames fail.

Interfaces: `decode_frame(packet)` returns the existing fields plus `rigid_bodies`, `custom_skeletons`, `skeletons`, `marker_set_data`. `Recorder.packet(packet, received)` saves `<QQI` receipt timestamps and byte length followed by the exact SDK packet. `--skeleton-space` records world/local/unknown.

## Task 2: Offline geometry and loading

Files: `modules/mocap/geometry.py`, `modules/common/recordings.py`, `tests/hdx/test_mocap_assets.py`.

- [x] Add literal expected world coordinates for a translated root and rotated child, world-mode skeletons, low-confidence nodes, repeated joint IDs across separate hands, missing parents, cycles and zero quaternions.
- [x] Verify failures; implement `skeleton_world(skeleton, space)` and `quaternion_matrix(values)` using only NumPy and standard library.
- [x] Extend `ReplayFrame` with default empty asset tuples. Share validation and viewport calculations across raw and paired loaders.
- [x] Verify old files load unchanged; unmatched records clear all assets; malformed new fields report file/line errors; viewport includes hand and rigid positions without scatter markers.

## Task 3: Replay, documentation and verification

Files: `modules/visualization/replay.py`, `workflow/display/_entry.py`, capture/display READMEs, `resources/sdk/hdx/fzmotion/README.md`, `tests/hdx/test_mocap_assets.py`.

- [x] Add Agg tests for hand links, rigid orientation axes, confidence filtering, frame changes and independent/combined preview export.
- [x] Verify failures; render hands by parent ID and rigid RGB axes; add replay coordinate-mode override and visible warnings for unknown coordinate mode.
- [x] Update usage examples, packet format, output schema and FZMotion transmission settings. Include synthetic demo assets so the feature is inspectable without hardware.
- [x] Run capture/display regression tests, new tests, real CLI demo captures and PNG exports; visually inspect the exported mocap figure.
- [x] Review final changed files and report hardware validation limits with ready-to-run commands.


## Verification result

- 68 capture, replay, SDK, fmdata and tactile tests passed with the configured capture interpreter.
- Real ZeroMQ loopback verified exact packet preservation before malformed/duplicate filtering and asset decode-to-offline-load integrity.
- Both workflow capture entries produced valid synthetic recordings; standalone and combined workflow replay exported PNGs successfully.
- Inspected the combined mocap and tactile previews in `output/validation/mocap_assets_20261116/combined_preview/`.
- Independent read-only code review found no blocking correctness issues.
- Existing marker/ADC CSV remains unchanged; full structured asset records are in JSONL, so a separate asset CSV was unnecessary.
- Physical device validation remains outstanding; use capture settings matching the actual FZMotion server.
