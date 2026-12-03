# Retargeting regression tests

Migrated from the original dex checkout. Canonical business modules live in
`modules/`, dependency source in `third_party/dex_retargeting`, and robot assets
in `resources/robots`. The two reference NPZ files preserve the original MANO
keypoints and independent Pinocchio FK reference values.

Run from the workspace root with the dex runtime and `PYTHONPATH=.`. Set
`MANO_MODEL_PATH=resources/mano/MANO_RIGHT.npz` (an absolute path is appropriate
for subprocess tests) to exercise real geometry and retargeting. Mimic tests
require the optional mimic runtime; they skip when its packages are absent.
The retained GPU video test remains opt-in via `MANO_RENDER_TEST=1` and
`MANO_SEQUENCE_PATH`.

Three optimizer cases explicitly skip Gaia left-hand configurations because
upstream supplies only the Gaia right-hand assets. No replacement assets or
relaxed numerical assertions were introduced.

Omitted legacy coverage remains in the archived original source: old layout and
facade tests, teleoperation, diagnostics/analysis scripts, download/setup CLI,
combined detect-and-visualize CLI, profiling generator and RViz helper tests,
thumb-export tests, and human-overlay-renderer tests. Those entry points are
outside the supported standalone workflows. Canonical trajectory, video
processing, numerical replay retargeting, MANO, mimic, and robot rendering
coverage is retained here. `tests/test_algorithm_layout.py` and
`tests/test_standalone_algorithms.py` cover the replacement module layout and
workflow launch behavior.

The migrated tests and reference fixtures retain the original dex source MIT
license, Copyright (c) 2023 Yuzhe Qin; see `LICENSE.dex-retargeting` here and the
vendor source license in `third_party/dex_retargeting/LICENSE`. Test edits only
update supported imports/resource paths and remove obsolete entry-point cases.
