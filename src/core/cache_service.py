import hashlib
import logging
import os
import threading
import uuid
import zipfile
from contextlib import suppress
from pathlib import Path
from typing import Any

import numpy as np

from src.core.paths import ProjectPaths

logger = logging.getLogger(__name__)


class CacheService:
    """
    Centralized service for managing disk caching of generated assets.
    Handles path resolution, hashing, validation, and threaded I/O.
    """

    def __init__(self, project_root: Path | None = None):
        self._explicit_root = project_root is not None
        self.project_root = (
            Path(project_root) if project_root is not None else ProjectPaths.root()
        )
        self.cache_dir = (
            self.project_root / "cache" if self._explicit_root else ProjectPaths.cache()
        )
        self._writers: list[threading.Thread] = []
        self._ensure_cache_dir()

    def _ensure_cache_dir(self):
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            print(f"[CacheService] Critical Error: Could not create cache dir: {e}")

    # --- Path Management ---

    def get_cache_path(self, source_path: Path, suffix: str) -> Path:
        """
        Generates a consistent, unique cache path using a hash of the full source path.
        Prevents collisions when multiple files have the same name (e.g. 'terrain.png').
        """
        path_hash = hashlib.md5(
            str(source_path.resolve()).encode("utf-8"), usedforsecurity=False
        ).hexdigest()[:12]
        filename = f"{source_path.stem}_{path_hash}{suffix}"
        return self.cache_dir / filename

    def get_asset_path(self, module: str, *parts: str) -> Path:
        """Helper to resolve paths to raw assets (e.g. modules/base/assets/...)."""
        if self._explicit_root:
            return self.project_root.joinpath("modules", module, "assets", *parts)
        return ProjectPaths.assets(module).joinpath(*parts)

    # --- Validation ---

    def compute_file_hash(self, file_path: Path) -> str:
        """Computes SHA-256 hash of a file for integrity checking."""
        sha256 = hashlib.sha256()
        try:
            with open(file_path, "rb") as f:
                for chunk in iter(lambda: f.read(4096 * 1024), b""):
                    sha256.update(chunk)
            return sha256.hexdigest()
        except FileNotFoundError:
            return "FILE_NOT_FOUND"

    def is_cache_valid(self, source_path: Path, cache_path: Path) -> bool:
        """Fast check based on file modification timestamps."""
        if not cache_path.exists():
            print(f"[CacheService] MISS: Cache file not found: {cache_path.name}")
            return False

        try:
            src_mtime = source_path.stat().st_mtime
            cache_mtime = cache_path.stat().st_mtime

            if cache_mtime <= src_mtime:
                print(f"[CacheService] STALE: {cache_path.name}")
                print(f"    - Source: {src_mtime} | Cache: {cache_mtime}")
                print(f"    - Diff: {cache_mtime - src_mtime}s")
                return False

            return True

        except OSError as e:
            print(f"[CacheService] ERROR: accessing file stats: {e}")
            return False

    # --- I/O Operations ---

    def load_numpy_array(
        self, path: Path, mmap_mode: str | None = None
    ) -> np.ndarray | None:
        """Loads a standard .npy file."""
        if not path.exists():
            return None
        try:
            return np.load(path, mmap_mode=mmap_mode)
        except (
            ValueError,
            OSError,
            TypeError,
            EOFError,
            RuntimeError,
            zipfile.BadZipFile,
        ):
            print(f"[CacheService] Load failed (corrupt?): {path.name}. Deleting.")
            with suppress(OSError):
                path.unlink()
            return None

    def save_numpy_array(
        self, path: Path, data: np.ndarray, in_background: bool = True
    ):
        """Saves a .npy file using atomic write pattern."""
        if in_background:
            writer = threading.Thread(
                target=self._save_numpy_worker, args=(path, data), daemon=False
            )
            writer.start()
            self._writers = [thread for thread in self._writers if thread.is_alive()]
            self._writers.append(writer)
        else:
            self._save_numpy_worker(path, data)

    def finish_writes(self) -> None:
        """Close outstanding temporary files before releasing a profile directory."""
        for writer in self._writers:
            writer.join()
        self._writers.clear()

    def _save_numpy_worker(self, path: Path, data: np.ndarray):
        """
        Atomic Write: Writes to a unique .tmp.npy file first, then renames.
        Prevents partial/corrupt files and concurrent writer collisions (issue #15).
        """
        unique_token = f"{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:8]}"
        tmp_path = path.parent / f"{path.name}.{unique_token}.tmp.npy"

        try:
            np.save(tmp_path, data)
            os.replace(tmp_path, path)
        except (
            ValueError,
            OSError,
            TypeError,
            EOFError,
            RuntimeError,
            zipfile.BadZipFile,
        ) as e:
            print(f"[CacheService] Save failed for {path.name}: {e}")
            if tmp_path.exists():
                with suppress(OSError):
                    tmp_path.unlink()

    def load_numpy_archive(self, path: Path) -> dict[str, Any] | None:
        """Loads a compressed .npz archive."""
        if not path.exists():
            return None
        try:
            with np.load(path, allow_pickle=False) as archive:
                return {name: archive[name].copy() for name in archive.files}
        except (OSError, ValueError, EOFError, zipfile.BadZipFile) as exc:
            logger.warning(
                "Cache archive %s is unreadable and will be regenerated: %s",
                path,
                exc,
            )
            return None

    def save_numpy_archive(self, path: Path, **kwargs):
        """Saves compressed .npz archives using an atomic replacement."""
        unique_token = f"{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:8]}"
        temporary_path = path.with_name(f"{path.name}.{unique_token}.tmp.npz")
        try:
            np.savez_compressed(temporary_path, **kwargs)
            os.replace(temporary_path, path)
        except (OSError, TypeError, ValueError) as exc:
            logger.error("Could not write cache archive %s: %s", path, exc)
            if temporary_path.exists():
                try:
                    temporary_path.unlink()
                except OSError as cleanup_error:
                    logger.warning(
                        "Could not remove temporary cache archive %s: %s",
                        temporary_path,
                        cleanup_error,
                    )
