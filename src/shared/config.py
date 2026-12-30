import json
from collections.abc import Sequence
from pathlib import Path

from src.shared.mods import (
    ModManifest,
    load_configured_module_dirs,
    load_requested_mods,
    resolve_project_mods,
)


class GameConfig:
    """
    Central configuration handler for the OpenPower engine.

    Responsibilities:
    1. Resolve file paths dynamically across built-in and external module roots.
    2. Provide isolated per-profile user_data and cache directories.
    3. Provide layered access to Data, Asset, and Localization directories.
    """

    def __init__(
        self,
        project_root: Path,
        *,
        module_dirs: Sequence[Path] = (),
        requested_mods: Sequence[str] | None = None,
        profile: str | None = None,
        user_data_dir: Path | None = None,
        cache_dir: Path | None = None,
    ):
        self.project_root = project_root.resolve()
        self.profile = str(profile).strip() if profile else None

        # Standard directory structure definitions
        self.modules_dir = self.project_root / "modules"
        self.module_dirs: list[Path] = []
        seen_dirs: set[Path] = set()
        for candidate in (
            self.modules_dir,
            *load_configured_module_dirs(self.project_root),
            *(Path(d).resolve() for d in module_dirs),
        ):
            resolved = candidate.resolve()
            if resolved not in seen_dirs:
                seen_dirs.add(resolved)
                self.module_dirs.append(resolved)

        self._configure_storage(cache_dir, user_data_dir)
        self.dev_mode: bool = True  # Default to True for dev-mode fail-fast testing

        # Keep both the user-requested list and the resolved dependency stack.
        # The client needs the same mod order as the server so layered data and
        # assets resolve consistently during startup.
        self.requested_mods: list[str] = (
            list(requested_mods) if requested_mods is not None else ["base"]
        )
        self.active_mods: list[str] = list(self.requested_mods)
        self.resolved_manifests: dict[str, ModManifest] = {}

        try:
            if requested_mods is None:
                self.requested_mods = load_requested_mods(self.project_root)
            resolved = resolve_project_mods(
                self.project_root,
                extra_module_dirs=module_dirs,
                requested_mods=self.requested_mods,
            )
            self.resolved_manifests = {manifest.id: manifest for manifest in resolved}
            self.active_mods = [manifest.id for manifest in resolved]
            if not self.active_mods:
                self.active_mods = list(self.requested_mods)
        except (ValueError, TypeError, RuntimeError, OSError, KeyError) as e:
            # Fall back to the raw mods.json order so tooling can still inspect
            # project paths while the startup error is surfaced elsewhere.
            print(f"[GameConfig] Failed to resolve active mods: {e}")
            try:
                if requested_mods is None:
                    self.requested_mods = load_requested_mods(self.project_root)
                self.active_mods = list(self.requested_mods)
            except (
                ValueError,
                TypeError,
                RuntimeError,
                OSError,
                KeyError,
            ) as load_error:
                print(f"[GameConfig] Failed to load mods.json: {load_error}")

    def _configure_storage(
        self, cache_dir: Path | None, user_data_dir: Path | None
    ) -> None:
        if cache_dir is not None:
            self.cache_dir = Path(cache_dir).resolve()
        elif self.profile:
            self.cache_dir = self.project_root / ".cache" / "profiles" / self.profile
        else:
            self.cache_dir = self.project_root / ".cache"

        if user_data_dir is not None:
            self.user_data_dir = Path(user_data_dir).resolve()
        elif self.profile:
            self.user_data_dir = (
                self.project_root / "user_data" / "profiles" / self.profile
            )
        else:
            self.user_data_dir = self.project_root / "user_data"

    def get_mod_dir(self, mod_id: str) -> Path:
        """Resolve the filesystem root for a mod across built-in and external dirs."""
        manifest = self.resolved_manifests.get(mod_id)
        if manifest is not None:
            return manifest.path
        for root in self.module_dirs:
            candidate = root / mod_id
            if candidate.exists():
                return candidate
        return self.modules_dir / mod_id

    def get_data_dirs(self) -> list[Path]:
        """
        Returns a list of data directories for all active mods.
        Used by DataLoader to scan for content.
        """
        dirs = []
        for mod_id in self.active_mods:
            mod_data_dir = self.get_mod_dir(mod_id) / "data"
            if mod_data_dir.exists():
                dirs.append(mod_data_dir)
        return dirs

    def get_write_data_dir(self) -> Path:
        """
        Returns the directory where the Editor should save changes.
        Writes to the last active mod's data directory.
        """
        if self.active_mods:
            return self.get_mod_dir(self.active_mods[-1]) / "data"
        return self.modules_dir / "base" / "data"

    def get_asset_path(self, subpath: str) -> Path:
        """
        Finds an asset (image/sound) by searching through active mods.
        """
        for mod_id in reversed(self.active_mods):
            path = self.get_mod_dir(mod_id) / "assets" / subpath
            if path.exists():
                return path
        fallback_mod = self.active_mods[0] if self.active_mods else "base"
        return self.get_mod_dir(fallback_mod) / "assets" / subpath

    def load_localization(self, locale: str) -> dict[str, str]:
        """Merge flat JSON localization catalogs across active mods in load order."""

        normalized_locale = str(locale or "").strip()
        if (
            not normalized_locale
            or normalized_locale in {".", ".."}
            or "/" in normalized_locale
            or "\\" in normalized_locale
        ):
            raise ValueError(
                "Locale must be a filename-safe identifier such as 'en-US'."
            )

        layer_ids = list(self.active_mods)
        translations: dict[str, str] = {}
        for mod_id in layer_ids:
            catalog_path = (
                self.get_mod_dir(mod_id)
                / "assets"
                / "localization"
                / f"{normalized_locale}.json"
            )
            if not catalog_path.is_file():
                continue
            try:
                with catalog_path.open("r", encoding="utf-8") as handle:
                    catalog = json.load(handle)
            except (OSError, json.JSONDecodeError) as exc:
                raise ValueError(
                    f"Invalid localization catalog: {catalog_path}"
                ) from exc
            if not isinstance(catalog, dict) or any(
                not isinstance(key, str) or not isinstance(value, str)
                for key, value in catalog.items()
            ):
                raise ValueError(
                    f"Localization catalog must map string keys to string values: {catalog_path}"
                )
            translations.update(catalog)
        return translations
