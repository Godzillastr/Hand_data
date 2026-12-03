# FZMotion → Gaia seven-method comparison

Implemented `workflow/retargeting/fzmotion_gaia_compare.py` for the user-confirmed order:
FZMotion skeleton, Joint Angle, Position, Vector, Keyvector, DexPilot, Hybrid, AKO.
The figure has two rows and four columns. A shared time slider, frame stepping,
playback speed and camera synchronization support inspection of saved results.

The input loader and sampling match the AKO workflow. All methods share one
fixed scale, proper palm alignment, Gaia right-hand geometry, true joint limits,
coupling map and mesh-based tip proxies. Position/Vector run in the configured
dex interpreter; the other methods run in mimic. DexPilot uses the existing
mimic implementation. Third-party optimizer code was not changed.

Each method saves its actual trajectory and solver configuration. Invalid
observations and failed solves remain NaN; display-only pose holding is marked
INVALID. Summaries include each method's valid samples and the common valid
intersection, using common tip-position, distal-direction and pinch-distance
diagnostics. These diagnostics do not measure physical contact accuracy.

## Recorded-session validation

Command:

```bash
python3 workflow/retargeting/fzmotion_gaia_compare.py \
  --session output/combined/20261116_161749_948858866 --unit mm \
  --snapshot-times 0 5.8 11.566059435
```

Output: `output/retargeting/20261116_161749_948858866_gaia_comparison/`.
The complete session produced 212 shared samples over 11.566059435 s,
with 204 valid samples and 8 missing-observation samples for every method.
The shared fixed scale was approximately 1.8454. Checked exact shared timestamps,
finite valid outputs, joint bounds and coupling for every saved method.
Source SHA-256 remained
`5ca8a30051784460bcf2e04d3dd9a9698c6f8b4fa570b79c64b09b13e6ee903f`.

First/middle/end PNGs were exported and inspected. The final source frame has
invalid observations; the screenshot correctly marks the held robot poses.
The headless replay CLI also completed successfully without solving again.
Interactive GUI behavior was reviewed in code but no desktop window was opened.

## Tests and review

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 ../.venvs/mimic/bin/python -m pytest \
  tests/retargeting/offline/test_fzmotion_comparison.py \
  tests/retargeting/retargeting/test_mimic_backend.py \
  tests/retargeting/retargeting/test_mimic_model.py \
  tests/test_algorithm_layout.py -q

PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 ../.venvs/mimic/bin/python -m pytest \
  tests/hdx/test_fzmotion_gaia.py -q
```

Results: 31 passed and 12 passed. The only warning was an upstream JAXopt
maintenance deprecation. Comparison tests run all seven real solver subprocesses,
check invalid rows, common-valid summaries, timing, geometry, limits/coupling,
and export the 2×4 figure. Independent read-only review found no actionable
correctness issues. Existing test and README references were updated to the
user-renamed `fzmotion_gaia_ako.py` entry. No notebooks, SDK sender or hardware
were changed or operated.

Usage examples and output details are in `workflow/retargeting/README.md`.
