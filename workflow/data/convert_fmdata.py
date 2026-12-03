"""Convert a supported Motar recording to an offline mocap replay session."""
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from modules.mocap.fmdata_session import main

if __name__ == "__main__":
    raise SystemExit(main())
