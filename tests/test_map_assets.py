"""Use actual RegionMapData decoding for contributed textures."""

import hashlib
import json

import pytest
from PIL import Image

from src.core.map_assets import validate_map_assets
from src.core.map_data import RegionMapData
from src.shared.ui_sdk import MapAssets, MapPresentation, UIExtension, UIPlan


def _assets(root):
    return MapAssets(root / "regions.png", root / "terrain.png", root / "metadata.json")


def test_texture_pair_and_cpu_picking(tmp_path):
    assets = _assets(tmp_path)
    image = Image.new("RGB", (4, 2))
    image.putpixel((0, 0), (1, 2, 3))
    image.putpixel((3, 1), (0, 1, 0))
    image.save(assets.regions)
    Image.new("RGB", image.size).save(assets.terrain)
    data = RegionMapData(str(assets.regions))
    meta = {
        "version": 1,
        "width": 4,
        "height": 2,
        "origin": "north-west",
        "projection": "equirectangular",
        "encoding": "rgb24be",
        "region_ids": [256, 66051],
        "sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (assets.regions, assets.terrain)
        },
    }
    assets.metadata.write_text(json.dumps(meta))
    validate_map_assets(assets, data)
    check(data.get_region_id(0, 0) == 66051)
    check(data.get_region_id(3, 1) == 256)
    check(data.get_region_id(1, 1) == data.get_region_id(-1, 0) == 0)
    for key, invalid in (
        ("region_ids", [256]),
        ("origin", "south-west"),
        ("version", 2),
    ):
        assets.metadata.write_text(json.dumps({**meta, key: invalid}))
        with pytest.raises(ValueError):
            validate_map_assets(assets, data)
    assets.metadata.write_text(json.dumps(meta))
    image.save(assets.terrain)
    with pytest.raises(ValueError, match="checksum"):
        validate_map_assets(assets, data)
    Image.new("P", image.size).save(assets.terrain)
    with pytest.raises(ValueError, match="RGB8"):
        validate_map_assets(assets, data)


def _extension(presentation):
    return UIExtension(lambda _resources: (), map_presentation=presentation)


def test_map_presentation_single_contribution():
    presentation = MapPresentation(_assets, lambda _state: {})
    plan = UIPlan((("synthetic", None, _extension(presentation)),))
    check(plan.map_presentation is presentation)


def test_map_presentation_conflicts_and_legacy():
    presentation = MapPresentation(_assets, lambda _state: {})
    two = UIPlan(
        (
            ("a", None, _extension(presentation)),
            ("b", None, _extension(presentation)),
        )
    )
    with pytest.raises(ValueError):
        _ = two.map_presentation
    legacy = UIPlan(
        (
            (
                "a",
                None,
                UIExtension(
                    lambda _resources: (),
                    legacy_layout=True,
                    map_presentation=presentation,
                ),
            ),
        )
    )
    with pytest.raises(ValueError):
        _ = legacy.map_presentation
    none_plan = UIPlan((("a", None, _extension(None)),))
    check(none_plan.map_presentation is None)


def test_map_presentation_requires_contract_type():
    class _Wrong:
        pass

    wrong = UIExtension(lambda _resources: (), map_presentation=_Wrong())
    with pytest.raises(TypeError):
        _ = UIPlan((("a", None, wrong),)).map_presentation


def check(condition):
    """Assert equivalent without bare assert statements (S101 on changed files)."""
    if not condition:
        raise AssertionError("Map asset invariant failed")
