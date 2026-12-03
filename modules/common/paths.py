"""Standalone workspace resources, dependencies and historical path mapping."""
from functools import lru_cache
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = ROOT / "data"
OUTPUT_ROOT = ROOT / "output"
RESOURCES_ROOT = ROOT / "resources"
THIRD_PARTY_ROOT = ROOT / "third_party"


def load_runtime():
    return json.loads((ROOT / "config/runtime.json").read_text(encoding="utf-8"))


def resource_path(name):
    value = Path(load_runtime()["paths"][name]).expanduser()
    return value if value.is_absolute() else ROOT / value


DEX_SOURCE_ROOT = resource_path("dex")
MIMIC_ROOT = resource_path("mimic")
SDK_ROOT = resource_path("sdk")
ROBOT_ROOT = resource_path("robots")
HAND_URDF_DIR = ROBOT_ROOT / "hands"
MANO_MODEL_PATH = resource_path("mano_model")
MANO_SAMPLE_PATH = resource_path("mano_sample")
MOCAP_DATA_ROOT = DATA_ROOT / "mocap"
COMBINED_DATA_ROOT = DATA_ROOT / "capture/combined"
LEGACY_DEX_OUTPUT_ROOT = OUTPUT_ROOT / "archive/dex"


def runtime_python(name):
    """Do not resolve interpreter symlinks: the containing venv selects packages."""
    value = Path(load_runtime()["python"][name]).expanduser()
    # Normalize parent components while preserving the interpreter symlink.
    return value if value.is_absolute() else Path(os.path.abspath(ROOT / value))


def add_dependency(name="dex"):
    import sys
    location = resource_path(name)
    source = location / "src" if (location / "src").is_dir() else location
    if str(source) not in sys.path:
        sys.path.insert(0, str(source))
    return location


@lru_cache(maxsize=1)
def _migration_paths():
    manifest = ROOT / "resources/migration_manifest.json"
    records = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else []
    return {row["old"]: row["new"] for row in records}


def resolve_resource_path(path):
    """Resolve saved absolute/relative legacy metadata without rewriting the data."""
    requested = Path(path).expanduser()
    if requested.exists():
        return requested
    # Keep saved metadata readable across both the root rename and the later
    # move into Hand_data. Independent sibling repositories are not remapped.
    if ROOT.name == "Hand_data":
        legacy_roots = (ROOT.parent, ROOT.parent.with_name("Hand"))
    elif ROOT.name == "Hand_Motion":
        legacy_roots = (ROOT.with_name("Hand"),)
    else:
        legacy_roots = ()
    project_entries = {
        "resources", "data", "output", "archives", "third_party", "config",
        "modules", "workflow", "docs", "reference", "notebooks", "requirements",
        "tests", "README.md", "dex-retargeting", "hdx_tactile_glove-main",
        "HandSDK", "handtest",
    }
    if requested.is_absolute():
        for legacy_root in legacy_roots:
            try:
                relative = requested.relative_to(legacy_root)
            except ValueError:
                continue
            if relative.parts and relative.parts[0] not in project_entries:
                continue
            relocated = ROOT / relative
            if relocated.exists():
                return relocated
            requested = relocated  # Continue older subproject migration aliases.
            break
    raw = requested.as_posix()
    try:
        key = requested.absolute().relative_to(ROOT).as_posix()
    except ValueError:
        key = raw
    mappings = _migration_paths()
    if key in mappings:
        return ROOT / mappings[key]
    # Files produced on another workstation may contain a different root prefix.
    for old, new in mappings.items():
        if raw.endswith("/" + old):
            return ROOT / new
    # Preserve the older pre-reorganization video/trajectory aliases as well.
    aliases = DATA_ROOT / "retargeting/relocations.json"
    if aliases.is_file():
        for row in json.loads(aliases.read_text(encoding="utf-8")):
            candidates = (row["old"], "dex-retargeting/" + row["old"])
            if key in candidates or any(raw.endswith("/" + old) for old in candidates):
                return DATA_ROOT / "retargeting" / row["new"].removeprefix("data/")
    return requested
