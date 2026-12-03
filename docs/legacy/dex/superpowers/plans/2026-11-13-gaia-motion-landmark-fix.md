# Gaia motion mismatch investigation and fix

User reports that the motion does not resemble MANO and supplies the 16-actuator limit table.

- [x] Compare all 16 limits with the original URDF: maximum difference 0.001992 degrees from rounded radians; no evidence that widening limits is needed.
- [x] Reproduce the missing thumb distal motion: old AKO thumb joint_4 stays at 8.594367 degrees; moving this joint does not change the old link-origin target.
- [x] Add failing tests for thumb-tip observability and CPU/MJX site consistency.
- [x] Add explicit distal mesh proxy sites, move distal-base semantics to link_4, and record exact offsets in trajectory metadata. Keep physical-contact calibration status explicit.
- [x] Reproduce palm-frame sensitivity: moving only the human thumb root while leaving wrist/tip targets fixed changes robot controls by up to 0.338465 radians.
- [x] Add a failing invariance test and change Gaia geometric alignment to wrist/index-base/pinky-base.
- [x] Fix the separate relative-model-path failure exposed during diagnosis, with a failing/passing regression test.
- [x] Run four geometric backends on all 180 frames in strict mode: no unsuccessful solver statuses, valid URDF limits and mimic couplings.
- [x] Preserve baseline outputs; render corrected videos into `output/mimic_gaia_corrected`.
- [x] Decode corrected videos as 180 frames at 30 FPS. Generate and inspect the first/middle/last frames of `ako_before_after.mp4` (1500×650).
- [x] Evaluate both AKO trajectories against the same wrist-relative mesh tip proxies and palm frame: RMSE 65.40 → 35.88 mm; distal angle 27.64 → 14.30 degrees. Record the frame/scale/landmark definition in the JSON report.
- [x] External integration suite: 23 passed, one upstream JAXopt warning. Original environment regression checks run separately; output recorded in the session.
- [x] Compile changed Python modules and check whitespace. Preserve source URDF and unrelated working-tree changes.

Limitations: proxy offsets are mesh-derived rather than measured contact points. Joint Angle's sign/zero mapping, per-finger size calibration, passive-joint law verification on hardware and task-specific fitting remain separate work. The sample still has visible mismatch; neither numeric convergence nor lower proxy error is presented as exact pose reproduction.
