"""Compatibility import for the canonical FZMotion decoder."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from modules.mocap.fzmotion import decode_frame, frame_type
