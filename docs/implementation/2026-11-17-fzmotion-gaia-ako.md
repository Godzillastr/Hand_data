# FZMotion right-hand AKO implementation and verification

Implemented `workflow/retargeting/fzmotion_gaia.py`: capture JSONL → validated vendor skeleton → wrist-local metre points → existing mimic AKO → Gaia right-hand trajectories. User confirmed the raw position unit is **mm** on 2026-11-17. Original capture metadata remains unchanged.

## Files and behavior

- `modules/retargeting/fzmotion_hand.py`: right-hand schema, vendor topology, current-marker evidence, structural-node provenance, explicit units and immutable input loading.
- `modules/retargeting/fzmotion_gaia.py`: real-time-index sampling, fixed palm scale, existing AKO core, invalid/failed-frame policy, NPZ/CSV/PKL/manifest exports and CLI.
- `modules/visualization/fzmotion_gaia.py`: saved timestamps, source skeleton/Gaia mesh comparison, invalid-frame visibility, play/pause/step/speed and headless PNG.
- `workflow/retargeting/fzmotion_gaia.py` and runtime launcher: configured mimic environment and caller-relative paths.
- `modules/mocap/geometry.py`: opt-in `verify_standard=True` enables existing marker evidence checks for correctly populated vendor parents. Default display behavior is unchanged.
- `tests/hdx/test_fzmotion_gaia.py`: 12 behavior/integration tests; two recorded keyframes are checked in as a small geometry fixture. Runtime launcher path coverage also includes the new entry.

Third-party solver sources, previous retargeters, capture/transport logic and original recordings were not changed. Git integration was left untouched because the parent checkout still contains an uncommitted directory relocation and the writable task workspace excludes its metadata.

## Real recording result

Command from the Hand_data root:

```bash
python3 workflow/retargeting/fzmotion_gaia.py \
  --session output/combined/20261116_161749_948858866 \
  --unit mm \
  --save-preview output/retargeting/20261116_161749_948858866_gaia_right_ako/preview.png
```

Output: `output/retargeting/20261116_161749_948858866_gaia_right_ako/`.

| Property | Result |
| --- | --- |
| Input | 1393 frames / 11.566059435 s |
| Sampled | 212 frames, at most 20 Hz apart from retained endpoint |
| Valid | 204 frames |
| Invalid | 8 frames: Thumb4 missing in 7, Thumb2 missing in 1 |
| Failed solves | 0 among accepted observations |
| Fixed palm scale | 1.8454335597333191 |
| Mean wrist-relative fingertip error | 32.38453959207195 mm |
| Mean distal direction error | 14.684128923053061° |
| Mean thumb-to-other-tip distance error | 14.347607730477149 mm |

Limits and the 20×16 coupling map were checked numerically on every valid output. All invalid angles remain NaN. Source-indexed monotonic nanoseconds and relative seconds match the original recording exactly. Valid-only PKL data match the corresponding complete NPZ rows.

Raw source SHA-256 before and after:

`5ca8a30051784460bcf2e04d3dd9a9698c6f8b4fa570b79c64b09b13e6ee903f`

The mean errors are geometry diagnostics against scaled/aligned human points, not physical contact accuracy or the AKO weighted/rescaled loss. Palm distance ratios are approximately 2.533, 1.845 and 1.076, showing differing human/robot palm proportions. Automatic scaling is a transparent starting point; the current visible mismatch needs further calibration/tuning for accurate task reproduction. No claim of exact posture or grasp matching is made.

An earlier nominal-grid sampling trial was preserved separately at `output/retargeting/20261116_161749_948858866_gaia_right_ako_grid_trial/`; the default output above was regenerated after enforcing minimum nonfinal sample intervals.

## Tests and review

Final feature/mimic/geometry/launcher regression command:

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 ../.venvs/mimic/bin/python -m pytest \
  tests/hdx/test_fzmotion_gaia.py tests/hdx/test_real_hand_compat.py \
  tests/retargeting/retargeting/test_mimic_model.py \
  tests/retargeting/retargeting/test_mimic_backend.py \
  tests/retargeting/retargeting/test_mimic_cli.py \
  tests/test_algorithm_layout.py -q
```

Result: **48 passed**, one upstream JAXopt deprecation warning. This includes actual AKO solves, limits/couplings, missing observations, timestamp preservation, a PNG render, invalid-frame replay status, corrected vendor parents and jittered sample timing. No optimizer doubles were used.

Additional existing mocap/geometry regressions in the environment with protocol dependencies:

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /home/dx/anaconda3/envs/dex_retarget/bin/python -m pytest \
  tests/hdx/test_mocap_assets.py tests/hdx/test_real_hand_compat.py \
  tests/hdx/test_fzmotion_sdk.py tests/hdx/test_combined_capture.py \
  tests/hdx/test_gaia_retarget.py \
  -k 'not LoopbackTests and not AssetTransportTests and not EndToEndTests' -q
```

Result: **43 passed, 9 deselected, 20 subtests passed**. The nine deselected existing cases are transport/end-to-end tests, outside the modified offline path.

A broader initial run in the mimic environment exposed unrelated missing `protobuf`/`zmq` dependencies and a sandbox-denied HTTP server socket. Relevant protocol tests were rerun in the existing dex environment above; network-dependent tests were not approved/run outside the sandbox. No dependencies were installed or capture behavior changed. Therefore this record does **not** claim that every repository test passed in one environment.

Independent read-only review found the supplied-parent validation gap and nominal-grid jitter issue. Both were reproduced by failing tests, fixed, and reviewed again with no further important findings. The reviewer also checked local/world equivalence, immutability and randomized sampling at 1/20/120 Hz.

The final PNG was rendered and visually inspected; the raw source fingerprint, timestamps, finite valid angles, NaN invalid angles, limits, couplings and PKL/NPZ agreement were rechecked after the final full run. Python compilation also passed for all new modules.

## Replay

```bash
python3 workflow/retargeting/fzmotion_gaia.py --replay \
  --output output/retargeting/20261116_161749_948858866_gaia_right_ako
```

Use a fresh `--output` directory for another fit; existing results are not overwritten. See `workflow/retargeting/README.md` for unit, scale, sampling, confidence and preview details.
