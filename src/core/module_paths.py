"""Scoped package lookup for the two audited module composition sites."""

import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from threading import RLock

from src.shared.mods import ModManifest

_lookup_lock = RLock()


@contextmanager
def module_paths(manifests: Sequence[ModManifest]) -> Iterator[None]:
    # SP2 uses top-level package imports. Base uses the modules namespace.
    # Keep dependency roots available during registration, even when a
    # dependency has no client entry point of its own.
    roots: list[str] = []
    packages: dict[str, Path] = {}
    for manifest in manifests:
        path = manifest.path.resolve()
        name = path.name
        if not name.isidentifier():
            raise RuntimeError(
                f"Module directory '{name}' must be a valid Python identifier."
            )
        if packages.setdefault(name, path) != path:
            raise RuntimeError(f"Ambiguous module package '{name}'")
        for root in (path.parent.parent, path.parent):
            if str(root) not in roots:
                roots.append(str(root))
    # Concurrent startup tasks must not undo one another's package search paths.
    with _lookup_lock:
        added = [root for root in roots if root not in sys.path]
        sys.path[:0] = added
        try:
            yield
        finally:
            for root in added:
                if root in sys.path:
                    sys.path.remove(root)


def check_entry_point(manifest: ModManifest, entry: object, filename: str) -> None:
    # Python caches packages across sessions. Never attach a stale factory
    # from another installation to the current manifest's resources.
    source = getattr(entry, "__file__", None)
    if (
        isinstance(source, str)
        and Path(source).resolve() != (manifest.path / filename).resolve()
    ):
        raise RuntimeError(f"Wrong {filename} package for {manifest.id}")
