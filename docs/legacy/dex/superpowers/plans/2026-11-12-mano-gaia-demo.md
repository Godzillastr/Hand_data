# MANO to Gaia Simple Demo Implementation Plan

**Goal:** Show one MANO right-hand pose and its GaiaHand retargeting result side by side.

**Architecture:** Use the existing smplx MANO loader and Gaia Position configuration. A single standalone example produces human geometry, exports one robot pose using the existing trajectory format, and optionally renders both hands. The user's latest request supersedes the earlier motion-sequence scope: no animation, sequence schema, or new optimization algorithm is required.

**Tech Stack:** NumPy, PyTorch, optional smplx, existing dex-retargeting, optional SAPIEN.

## Constraints

- Preserve all existing migration edits in the working tree; add one example and focused tests.
- Accept an explicit local MANO right model path; never commit MANO model data.
- `--help` and numerical export must not initialize a renderer.
- Support mean and flat MANO poses, with a positive position scale.
- Use a consistent wrist-local frame for MANO mesh and keypoints.
- Save joint names and map by name when loading Gaia in SAPIEN.

## Task 1: Geometry and numerical retargeting

- [x] Create `tests/offline/test_demo_mano_gaia.py` before implementation. Check the 21-point reorder using labeled coordinates, wrist centering, invalid shapes, positive scale, and CLI help. Add an integration test using `MANO_MODEL_PATH` to compare real mean/flat geometry and finite Gaia output with correct mimic relations.
- [x] Run `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest tests/offline/test_demo_mano_gaia.py -q`; confirm the new module is missing.
- [x] Create `example/offline/demo_mano_gaia.py` with `mano_keypoints(joints)` and `compute_demo(model_path, pose='mean', scale=1.4)`; use smplx lazily and the existing Position YAML.
- [x] Run the tests against the actual local cleaned MANO model and verify saved trajectory compatibility.

## Task 2: Reviewable visual demo and documentation

- [x] Extend the entry point with optional SAPIEN display and `--output-image` for headless snapshot verification. Use a temporary OBJ for the one static MANO mesh and reuse the existing URDF package-path rewrite.
- [x] Run the actual headless demo, inspect the rendered image, and adjust only its camera/layout if needed.
- [x] Add usage to `docs/mano_gaia_workflow.md` and link from `example/README.md`. Document mean versus flat poses, setup, model path, and `--no-viewer` numerical mode.
- [x] Run the new tests plus existing Gaia/trajectory tests and report the actual verified outcome.

## Verification result

- Real MANO mean and flat poses both passed the numerical integration test, including URDF limits and mimic relations.
- Selected regression suite: 41 passed, 1 upstream warning.
- Headless GPU image rendered and visually inspected: `output/mano_demo/mano_gaia.png`.
- Interactive viewer opened and exited successfully (exit code 0).
- `py_compile` and `git diff --check` passed.
- Model preparation and `smplx==0.1.28` installation completed on this machine; model files remain in ignored output storage.
