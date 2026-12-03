# fmdata replay session conversion

The user requested conversion of `workflow/data/Data 2026-11-27 20-58-07.fmdata`
to a directory accepted by `workflow/display/mocap.py --input`.

Design: add a separate, sample-validated converter for the supplied Motar
V100R001C01B024 layout. Keep the original file and legacy scattered-marker
reader unchanged. Decode configuration names, parent IDs, per-frame independent
markers, rigid poses and associated markers, and custom skeleton poses and
associated markers. Reject unknown versions, layouts, index offsets, timestamps,
non-finite values, inconsistent IDs and nonzero unsupported trailing fields.

Write `mocap_raw.jsonl`, `metadata.json` and `conversion_report.json` into a new
directory only. The replay timestamp field contains elapsed source microseconds
converted to integer nanoseconds, explicitly identified as an offline timeline
in metadata. Preserve original timestamps, coordinates, confidence, uninterpreted
rigid floats/flags and configuration bytes. Do not invent BLE data or SDK packets.
Use the existing marker-verified standard-hand geometry adapter to determine
local/world space; retain source confidence whenever the adapter derives a
visible joint from a matching observed marker. Preserve missing observations.

- [x] Add regression tests for the supplied file, invalid indexes/layouts,
      missing observations, refusal to overwrite and replay loading.
- [x] Run tests and confirm failure because the converter is absent.
- [x] Implement `modules/mocap/fmdata_session.py` and the workflow launcher.
- [x] Run conversion tests and the relevant existing fmdata/replay tests.
- [x] Convert all 6103 frames to `output/mocap/20261127_205807_fmdata`.
- [x] Run the actual display launcher with `--save-preview` and inspect the PNG.
- [x] Document the reusable conversion command and verified scope.

Validation: six conversion tests pass, including all-frame parsing, missing
observations, corrupt footer/tail/2D observation indices and non-overwrite.
Fifty existing fmdata, asset and replay regression tests pass using the
configured capture/display environment (local test sockets required running
that suite outside the sandbox). The actual workflow display launcher loaded
all 6103 JSONL frames and exported the visually inspected 8-second preview.
Independent code review identified missing 2D index bounds; a failing corruption
test reproduced it, both independent and associated observations were fixed,
and the reviewer confirmed the fix.

No worktree or git commit: this directory is part of an existing user
reorganization, and the parent repository's git metadata is read-only.
