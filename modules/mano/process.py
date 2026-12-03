"""Generate the existing MANO geometry NPZ from validated motion NPZ."""
import argparse
from pathlib import Path
from modules.common.paths import OUTPUT_ROOT

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-path', type=Path, required=True)
    parser.add_argument('--mano-model-path', type=Path, required=True)
    parser.add_argument('--output-path', type=Path, default=OUTPUT_ROOT / 'mano/mano_geometry.npz')
    args = parser.parse_args(argv)
    from modules.mano.motion import load_motion, generate_mano_geometry
    import numpy as np
    source = args.input_path.expanduser().resolve()
    model = args.mano_model_path.expanduser().resolve()
    output = args.output_path.expanduser()
    # NumPy appends this suffix itself; validate that actual destination first.
    if not str(output).endswith('.npz'):
        output = Path(str(output) + '.npz')
    output = output.resolve()
    if output in (source, model):
        parser.error('Output must differ from input and model')
    geometry, _ = generate_mano_geometry(model, load_motion(source))
    output.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(output, **geometry)
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
