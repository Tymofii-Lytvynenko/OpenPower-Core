"""Load optional module presentation extensions at the application boundary."""

from __future__ import annotations

import importlib
from collections.abc import Sequence
from pathlib import Path
from types import MappingProxyType

from src.core.module_paths import check_entry_point, module_paths
from src.shared.config import GameConfig
from src.shared.mod_api import (
    CLIENT_PRESENTATION_API_VERSION,
    ClientPresentationContribution,
)
from src.shared.mods import (
    ModManifest,
    discover_mods,
    discover_mods_in_dirs,
    resolve_mod_load_order,
)
from src.shared.ui_sdk import UI_API_VERSION, UI_PLAN, Resources, UIPlan


def load_client_presentation(config: GameConfig) -> MappingProxyType[str, object]:
    """Load active modules' optional client APIs without importing them from UI code."""

    roots: Sequence[Path] = getattr(config, "module_dirs", ())
    available = (
        discover_mods_in_dirs(roots) if roots else discover_mods(config.modules_dir)
    )
    extensions = []
    load_order = resolve_mod_load_order(config.active_mods, available)
    values: dict[str, object] = {}
    owners: dict[str, str] = {}

    with module_paths(load_order):
        for manifest in load_order:
            if not (manifest.path / "client_presentation.py").is_file():
                continue
            package_name = manifest.path.name
            extension = importlib.import_module(
                f"modules.{package_name}.client_presentation"
            )
            contribution = _read_contribution(manifest, extension)
            if contribution.ui is not None:
                if contribution.ui.api_version != UI_API_VERSION:
                    raise RuntimeError(
                        f"{manifest.id}: unsupported UI API {contribution.ui.api_version}"
                    )
                extensions.append(
                    (manifest.id, Resources(manifest.path.resolve()), contribution.ui)
                )

            _merge_values(manifest.id, contribution, owners, values)

    if extensions:
        plan = UIPlan(tuple(extensions))
        # Reject ambiguous setup before allocating any server resources.
        _ = plan.setup
        _ = plan.map_presentation
        values[UI_PLAN] = plan
    return MappingProxyType(values)


def _read_contribution(
    manifest: ModManifest, extension: object
) -> ClientPresentationContribution:
    check_entry_point(manifest, extension, "client_presentation.py")
    contribute = getattr(extension, "contribute_client_presentation", None)
    if not callable(contribute):
        raise TypeError(
            f"Module '{manifest.id}' client_presentation.py must define "
            "contribute_client_presentation()."
        )
    contribution = contribute()
    if not isinstance(contribution, ClientPresentationContribution):
        raise TypeError(
            f"Module '{manifest.id}' returned an invalid client presentation contribution."
        )
    if contribution.api_version != CLIENT_PRESENTATION_API_VERSION:
        raise RuntimeError(
            f"Module '{manifest.id}' targets client presentation API "
            f"{contribution.api_version}; engine requires "
            f"{CLIENT_PRESENTATION_API_VERSION}."
        )

    return contribution


def _merge_values(
    owner: str,
    contribution: ClientPresentationContribution,
    owners: dict[str, str],
    values: dict[str, object],
) -> None:
    for key, value in contribution.values.items():
        if key == UI_PLAN or not isinstance(key, str) or not key.strip():
            raise TypeError(f"Module '{owner}' provided an invalid presentation key.")
        previous_owner = owners.get(key)
        if previous_owner is not None:
            raise RuntimeError(
                f"Modules '{previous_owner}' and '{owner}' both provide "
                f"client presentation key '{key}'."
            )
        owners[key] = owner
        values[key] = value
