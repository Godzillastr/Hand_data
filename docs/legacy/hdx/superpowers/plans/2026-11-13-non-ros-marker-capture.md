# Non-ROS Marker Capture Implementation Plan

**Goal:** Directly receive SDK independent markers and BLE tactile samples, pair by host receipt time, and save both without ROS.

**Architecture:** Add a schema-backed SDK decoder, replace the old UDP backend with ZeroMQ, and preserve the recorder/pairer. Only the SDK interface is retained, as requested by the user.

**Tech Stack:** Python 3.12, bleak, pyzmq, protobuf; vendor B014 schema from the supplied archive.

## Global Constraints

- Independent `Frame.markers` only; never replace them with a rigid body or synthesize absent markers.
- Keep source timestamps unconverted; matching uses `time.perf_counter_ns()`.
- Demo remains standard-library-only; live SDK dependencies are lazy imports.
- Work in the requested directory: the parent repository has no commits and the whole project is untracked, so creating a worktree cannot preserve this project.
- Do not change FZMotion recording or broadcast state through SDK control requests.

## Task 1: SDK decoder and capture backend

- [x] Add fixed wire fixtures exercising `decode_frame(packet)` for marker IDs/names/XYZ and source timestamps; malformed/nonfinite/duplicate markers must fail.
- [x] Run `.venv-linux/bin/python -m unittest discover -s tests -p test_fzmotion_sdk.py -v` and confirm the new feature is missing.
- [x] Extract only the SDK proto, generate its descriptor with `protoc --descriptor_set_out`, and implement lazy decoding in `sdk/fzmotion/__init__.py`.
- [x] Replace old UDP with the ZeroMQ receive loop in `examples/glove_mocap_capture.py`; remove UDP parameters and protocol parsers.
- [x] Run decoder and network tests; assert literal marker coordinates and IDs at the real queue/recording boundary.

## Task 2: diagnostic modes, outputs and docs

- [x] Add CLI integration tests for SDK mode, mocap-only output and unsuccessful no-data sessions.
- [x] Add `--mocap-only`, SDK port/timeout parameters, source timestamps and marker names in CSV, validity and gap statistics in metadata.
- [x] Run the full suite with local socket permission and ROS environment cleared; inspect final results.
- [x] Update `requirements-capture.txt`, README and COMBINED_CAPTURE.md with Ubuntu commands and FZMotion scatter settings.
- [x] Test live SDK capture (320 frames, 8 markers, no decode errors) and attempt 12-second BLE combined capture (1264 mocap frames, no TG629-L found, correctly unsuccessful). Independent review found and verified a shutdown-drain race fix. Physical BLE joint validation subsequently passed: 25 seconds, 4435 valid tactile frames, 2287 mocap frames with 8 independent markers each, all 4435 tactile frames paired, 35480 CSV marker rows verified. See artifacts/live_combined_validation/20261113_215047_200056464/validation.json.
