"""The linter must see the same external namespaces as runtime discovery."""

import json
import os

import pytest

from src.shared.ui_sdk import Resources, UIExtension, UIFeature, UIPlan
from tests.architecture.helpers import (
    custom_fixture_root,
    import_fixture,
    run_architecture_tool,
    write_file,
)
from tools.architecture_check import _external_module_roots, _run_import_linter


def test_only_configured_external_module_roots(tmp_path, monkeypatch):
    engine = tmp_path / "engine"
    engine.mkdir()
    for name in ("alpha", "beta", "unrelated"):
        directory = tmp_path / name / "modules" / name
        directory.mkdir(parents=True)
        (directory / "mod.toml").write_text(f'id = "{name}"', encoding="utf-8")
    (engine / "mods.json").write_text(
        json.dumps({"module_dirs": ["../alpha/modules"]}), encoding="utf-8"
    )
    monkeypatch.setenv(
        "OPENPOWER_MOD_DIRS", os.pathsep.join(("../beta/modules", "../alpha/modules"))
    )
    roots = _external_module_roots(engine)
    if roots != [tmp_path / "alpha", tmp_path / "beta"]:
        raise AssertionError(roots)


@pytest.mark.parametrize("external", [False, True])
def test_namespace_marker_keeps_linter_graph_complete(tmp_path, monkeypatch, external):
    engine = tmp_path / "engine"
    import_fixture(
        engine,
        source="src.engine",
        forbidden="modules",
        source_path="src/engine",
        source_code="import modules.demo\n" if external else "",
    )
    (engine / "modules" / "__init__.py").unlink()
    write_file(engine, "modules/namespace.py", '"""Namespace marker."""\n')
    monkeypatch.delenv("OPENPOWER_MOD_DIRS", raising=False)
    if external:
        write_file(tmp_path, "sibling/modules/demo/__init__.py", "")
        write_file(engine, "mods.json", '{"module_dirs": ["../sibling/modules"]}')
    code, output = _run_import_linter(engine)
    if external and (code == 0 or "modules.demo" not in output):
        raise AssertionError(output)
    if not external and code != 0:
        raise AssertionError(output)


def test_namespace_marker_cannot_hide_imports(tmp_path):
    custom_fixture_root(tmp_path)
    write_file(tmp_path, "modules/namespace.py", "import src.engine\n")
    result = run_architecture_tool(tmp_path)
    expected = "Architecture root initializer must contain only a docstring"
    if result.returncode == 0 or expected not in result.stdout:
        raise AssertionError(result.stdout + result.stderr)


def test_custom_menu_needs_one_renderable_owner(tmp_path):
    def plan(*features):
        return UIPlan((("game", Resources(tmp_path), UIExtension(lambda _: features)),))

    with pytest.raises(ValueError, match="menu provider requires a HUD"):
        plan(UIFeature("no_draw", provides_menu=True)).compose()
    with pytest.raises(ValueError, match="Duplicate menu"):
        plan(
            *(
                UIFeature(name, hud=lambda *_: None, provides_menu=True)
                for name in ("a", "b")
            )
        ).compose()
