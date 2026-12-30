"""Verify imported textures against the same raster used for CPU picking."""

import hashlib
import json
import struct
from pathlib import Path

import numpy as np

from src.core.map_data import RegionMapData
from src.shared.ui_sdk import MapAssets


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_map_assets(assets: MapAssets, data: RegionMapData) -> None:
    """Fail closed on stale texture pairs or lossy region conversions."""
    meta = json.loads(assets.metadata.read_text(encoding="utf-8"))
    expected = {
        "version": 1,
        "encoding": "rgb24be",
        "projection": "equirectangular",
        "origin": "north-west",
        "width": data.width,
        "height": data.height,
    }
    if data.source_path != assets.regions.resolve() or data.width != 2 * data.height:
        raise ValueError("Expected a 2:1 region raster matching the picking source")
    if not isinstance(meta, dict) or any(meta.get(k) != v for k, v in expected.items()):
        raise ValueError("Incompatible map metadata")
    hashes = meta.get("sha256")
    for path in (assets.regions, assets.terrain):
        _validate_texture(path, hashes)
    ids = np.unique(data.packed_map)
    if (
        not ids.size
        or ids[0] != 0
        or len(ids) < 2
        or ids[1:].tolist() != meta.get("region_ids")
    ):
        raise ValueError(
            "Map must reserve zero and contain exactly the declared regions"
        )


def _validate_texture(path: Path, hashes: object) -> None:
    # OpenCV IMREAD_COLOR also accepts palettes, other formats and 16-bit
    # inputs. A lossy conversion here would silently change picking IDs.
    with path.open("rb") as stream:
        header = stream.read(26)
    if header[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" or len(header) != 26:
        raise ValueError(f"Expected a PNG header: {path.name}")
    width, height, depth, mode = struct.unpack(">IIBB", header[16:])
    if width != height * 2 or depth != 8 or mode != 2:
        raise ValueError(f"Expected a 2:1 RGB8 texture: {path.name}")
    if not isinstance(hashes, dict) or hashes.get(path.name) != _digest(path):
        raise ValueError(f"Map texture checksum mismatch: {path.name}")
