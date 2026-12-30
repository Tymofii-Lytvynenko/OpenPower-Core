from __future__ import annotations

import pytest

from tests.architecture.helpers import import_fixture, run_import_linter, write_file


@pytest.mark.parametrize(
    ("source", "forbidden", "source_path", "code"),
    [
        ("src.shared", "src.engine", "src/shared", "import src.engine\n"),
        ("src.core", "src.client", "src/core", "import src.client\n"),
        ("src.engine", "src.server", "src/engine", "import src.server\n"),
        ("src.engine", "modules", "src/engine", "from modules import base\n"),
        ("src.client", "src.engine", "src/client", "import src.engine\n"),
        ("src.server", "src.client", "src/server", "import src.client\n"),
        ("modules", "src.client", "modules/demo", "import src.client\n"),
        ("src.client", "modules", "src/client", "from modules import demo\n"),
    ],
    ids=(
        "shared-engine",
        "core-client",
        "engine-server",
        "engine-module",
        "client-engine",
        "server-client",
        "module-client",
        "client-module",
    ),
)
def test_forbidden_layer_imports_exit_nonzero(
    tmp_path, source, forbidden, source_path, code
):
    import_fixture(
        tmp_path,
        source=source,
        forbidden=forbidden,
        source_path=source_path,
        source_code=code,
    )

    result = run_import_linter(tmp_path)

    if not (result.returncode != 0):
        raise AssertionError("result.returncode != 0")
    if "BROKEN" not in result.stdout:
        raise AssertionError("'BROKEN' in result.stdout")


def test_import_hidden_under_type_checking_is_still_forbidden(tmp_path):
    import_fixture(
        tmp_path,
        source="src.shared",
        forbidden="src.engine",
        source_path="src/shared",
        source_code=(
            "from typing import TYPE_CHECKING\n"
            "if TYPE_CHECKING:\n"
            "    import src.engine\n"
        ),
    )

    result = run_import_linter(tmp_path)

    if not (result.returncode != 0):
        raise AssertionError("result.returncode != 0")
    if "src.shared" not in result.stdout:
        raise AssertionError("'src.shared' in result.stdout")


def test_protected_engine_api_rejects_mod_importer(tmp_path):
    import_fixture(
        tmp_path,
        source="modules",
        forbidden="src.engine.mod_manager",
        source_path="modules/base",
        source_code="from src.engine.mod_manager import ModManager\n",
        contract_type="protected",
    )

    result = run_import_linter(tmp_path)

    if not (result.returncode != 0):
        raise AssertionError("result.returncode != 0")
    if "src.engine.mod_manager" not in result.stdout:
        raise AssertionError("'src.engine.mod_manager' in result.stdout")


def test_forbidden_contract_reports_transitive_import_path(tmp_path):
    import_fixture(
        tmp_path,
        source="src.shared",
        forbidden="src.engine",
        source_path="src/shared",
        source_code="import src.core\n",
    )
    write_file(tmp_path, "src/core/__init__.py", "import src.engine\n")

    result = run_import_linter(tmp_path)

    if not (result.returncode != 0):
        raise AssertionError("result.returncode != 0")
    if "src.shared" not in result.stdout:
        raise AssertionError("'src.shared' in result.stdout")
    if "src.core" not in result.stdout:
        raise AssertionError("'src.core' in result.stdout")
    if "src.engine" not in result.stdout:
        raise AssertionError("'src.engine' in result.stdout")


def test_independence_contract_reports_full_host_cycle(tmp_path):
    import_fixture(
        tmp_path,
        source="src.client",
        forbidden="src.server",
        source_path="src/client",
        source_code="import src.server\n",
        target_code="import src.client\n",
        contract_type="independence",
    )

    result = run_import_linter(tmp_path)

    if not (result.returncode != 0):
        raise AssertionError("result.returncode != 0")
    if "src.client" not in result.stdout:
        raise AssertionError("'src.client' in result.stdout")
    if "src.server" not in result.stdout:
        raise AssertionError("'src.server' in result.stdout")


def test_allowed_lower_layer_import_remains_valid(tmp_path):
    import_fixture(
        tmp_path,
        source="src.engine",
        forbidden="src.server",
        source_path="src/engine",
        source_code="import src.core\n",
        target_code="",
    )
    write_file(tmp_path, "src/core/__init__.py", "\n")

    result = run_import_linter(tmp_path)

    if not (result.returncode == 0):
        raise AssertionError(result.stdout + result.stderr)


def test_independent_ui_must_not_import_legacy_panels(tmp_path):
    from tests.architecture.helpers import custom_fixture_root

    custom_fixture_root(tmp_path)
    write_file(tmp_path, "src/client/ui/module_ui.py", "import src.client.ui.panels\n")
    result = run_import_linter(tmp_path)
    if (
        result.returncode == 0
        or "Independent UI composition cannot pull in legacy gameplay BROKEN"
        not in result.stdout
    ):
        pytest.fail(result.stdout + result.stderr)


def test_navigation_cannot_restore_legacy_host(tmp_path):
    from tests.architecture.helpers import custom_fixture_root

    custom_fixture_root(tmp_path)
    write_file(
        tmp_path,
        "src/client/services/navigation_service.py",
        "import src.client.views.game_view\n",
    )
    result = run_import_linter(tmp_path)
    if (
        result.returncode == 0
        or "Gameplay navigation cannot select legacy hosts BROKEN" not in result.stdout
    ):
        pytest.fail(result.stdout + result.stderr)
