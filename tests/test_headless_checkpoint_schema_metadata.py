"""Module-owned checkpoint compatibility metadata need not normalize their data."""

import json

import polars as pl
import pytest

from src.server.session import headless_services
from src.shared.config import GameConfig
from src.shared.state import GameState


def test_headless_schema_versions_are_saved_and_checked_without_table_changes(tmp_path):
    config = GameConfig(tmp_path, user_data_dir=tmp_path, requested_mods=[])
    versions = {"synthetic": 2, "optional": 1}
    services = headless_services(config, checkpoint_schema_versions=versions)
    state = GameState(tables={"synthetic": pl.DataFrame({"value": [1.5]})})
    if not services.save(tmp_path, "slot", state):
        raise AssertionError("Synthetic checkpoint not saved")
    path = tmp_path / "saves" / "slot" / "meta.json"
    meta = json.loads(path.read_text())
    if meta["schema_versions"] != versions:
        raise AssertionError("Declared module versions must be preserved")
    loaded = services.load(tmp_path, "slot")
    if loaded is None or loaded.tables.keys() != state.tables.keys():
        raise AssertionError("Metadata must not materialize optional tables")
    if not loaded.tables["synthetic"].equals(state.tables["synthetic"]):
        raise AssertionError("Metadata checks must not normalize module data")

    meta["schema_versions"]["synthetic"] = 3
    path.write_text(json.dumps(meta))
    with pytest.raises(ValueError, match="requires newer schema version 3"):
        services.load(tmp_path, "slot")

    # A legacy checkpoint without per-table metadata still goes through the
    # module's own existing version migration and world validation.
    meta.pop("schema_versions")
    path.write_text(json.dumps(meta))
    if services.load(tmp_path, "slot") is None:
        raise AssertionError("Legacy checkpoint must remain loadable")
