# FZMotion right hand to Gaia with AKO

User approved implementation of the discussed skeleton adapter plus existing AKO backend on 2026-11-17. This is an offline file workflow; it does not connect to devices.

## Input and geometry

Read `mocap_raw.jsonl` from a capture session, selecting the explicitly named `RightHandSys0` custom skeleton (type 1, 22 documented nodes). Use the existing marker-verified FZMotion compatibility adapter to restore omitted parents and determine local/world mode. The same evidence validation applies when the documented parents are already populated, via an opt-in helper parameter preserving existing display behavior. With an explicit local/world override, accept known vendor topology even without scatter evidence, but continue requiring valid observations. Never modify source records. Preserve receipt timestamps and source frame numbers.

Map nodes 0..16,18..21 to the standard 21-point order. Node 17 is a structural ancestor of the little finger; node 1 is the thumb structural base. Structural transforms may participate in FK with a nonzero quaternion, but are explicitly recorded as inferred structural geometry. Every other mapped node must be observed or independently verified by a current named scatter marker. Reject missing nodes, zero/nonfinite quaternions, invalid hand layouts, duplicate IDs, non-increasing timestamps, degenerate geometry, and ambiguous coordinate modes. Do not interpolate missing observations.

Require a confirmed `mm/cm/m` unit from metadata or `--unit`; unknown units are accepted only by inspection, not by retargeting. Convert to metres and remove the root rigid transform. AKO's existing palm alignment maps the wrist/index-base/little-base triplet to Gaia; no assumed world-axis mapping is needed. Estimate a fixed scale once from the median pairwise palm-distance ratios on the first valid sampled frame, or use an explicit positive scale. Record the calibration frame and ratio; do not reuse the old MANO default 1.4 blindly.

## Optimization and output

Reuse `MimicGaiaRetargeter('ako')` without changing third-party loss code. Optimize 16 controls, derive 20 angles through the existing coupling map and bounds. Preserve success/status/timing and reset solver state after invalid frames or unsuccessful solves. Keep invalid angle rows NaN. Sample at at most 20 Hz by default using actual received samples; retain sample and source timing. Advance relative to the previous actual selected sample to enforce the rate cap under jitter; the final endpoint is always retained and may be closer than one interval.

Create a new output directory and refuse overwrite. Export `trajectory.npz`, `gaia_right.csv`, `manifest.json`, and valid-frame `human_keypoints.pkl`/`gaia_right.pkl`. Include hashes, units, original times/frame IDs, inferred structural nodes, algorithm configuration, solver state, and geometric-proxy limitations. Compute wrist-relative tip, tip-pair distance and distal-direction errors against the same aligned, scaled human geometry; these are diagnostic errors, not physical contact accuracy or the exact weighted AKO loss.

## User entry and preview

Add `workflow/retargeting/fzmotion_gaia.py` with configured mimic runtime, caller-relative paths, `--inspect`, `--unit`, `--skeleton-space`, `--scale`, `--fps`, `--max-frames`, `--output`, `--replay`, and `--save-preview`. Default fitting is headless; replay is explicit. Preview shows the source skeleton and Gaia meshes/target points, timed from saved timestamps, with visible invalid-frame status. Static preview works with Agg. No hardware commands.

## Validation

Use controlled fixtures to check vendor parent restoration, local/world equivalence, rigid-motion invariance, structural confidence handling, missing-point rejection, and units. Run a real AKO integration on a few recorded/synthetic poses to verify movement, bounds, couplings, time preservation and output validity. Run the full recording only with a confirmed unit or in a separately named trial directory with an explicit recorded unit assumption. Inspect the preview image and run relevant existing mocap/retargeting regressions.
