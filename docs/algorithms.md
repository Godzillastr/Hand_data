# MANO and retargeting workflows

Custom algorithm implementation lives in `modules/mano` and `modules/retargeting`; trajectory validation and persistence live in `modules/common/trajectory_io.py`. The dex optimizer lives in `third_party/dex_retargeting/src`, mimic upstream in `third_party/mimic_retargeter_lab`, robot assets in `resources/robots/hands`, and SDK resources in `resources/sdk`. The removed legacy project roots are no longer import or resource dependencies.

Run these files with `python3` from any working directory. `--help` does not load GPU libraries. `--python /path/to/bin/python` overrides the configured runtime without resolving virtualenv symlinks.

```sh
python3 workflow/mano/process.py --input-path motion.npz --mano-model-path MANO_RIGHT.npz
python3 workflow/retargeting/run.py --input-path motion.npz --mano-model-path MANO_RIGHT.npz
python3 workflow/retargeting/compare.py --input-path motion.npz --mano-model-path MANO_RIGHT.npz
```

The HaWoR video extraction backend and its workflow entrypoint have been removed. Current MANO functionality starts from an existing supported motion NPZ. The configured MANO interpreter now uses the dex_retarget environment.

Processing accepts the existing validated MANO motion NPZ (`poses`, `betas`, FPS and frame indices) and exports the existing geometry NPZ representation. It requires a separately available MANO model. It does not invent a new HaWoR conversion format.

Retargeting uses the existing MANO-to-keypoints Position algorithm. Comparison prepares shared geometry and invokes the mimic runtime for its supported methods. Both export trajectories and use no renderer by default; add `--render` for MP4 output. No workflow controls hardware. Outputs default beneath `output/mano` or `output/retargeting`; default sample input is `data/mano/interhand_sample.npz` and the model is `resources/mano/MANO_RIGHT.npz`. Configure interpreters in `config/runtime.json`.

Saved human keypoint PKL/NPZ files can instead use `workflow/retargeting/run.py --source keypoints --input-path human.pkl --robot-name gaia --retargeting-type position`. The existing `position`, `vector`, and `dexpilot` methods, saved handedness validation and trajectory format are preserved. This path exports a trajectory; rendering implementation lives in `modules/visualization/robot_render.py`. The three new display workflows read mocap/tactile recordings, not robot joint trajectories. The canonical shared detection/trajectory implementation is `modules/retargeting/video_pipeline.py`, with shared detection in `modules/common/single_hand_detector.py`. MANO-specific solver logic lives in `modules/retargeting/position.py`.

Explicit relative input, model and output paths are interpreted from the directory where you invoke the workflow, including `--option=value` syntax and the keypoint `--human-joint-path` alias. Comparison applies the same rule to `--output-dir` and `--mimic-python`; interpreter paths retain virtualenv symlinks. These values are made absolute before the subprocess starts from the workspace root. MANO processing validates the final `.npz` filename (including NumPy's appended suffix) before checking that outputs cannot overwrite the input or model.
