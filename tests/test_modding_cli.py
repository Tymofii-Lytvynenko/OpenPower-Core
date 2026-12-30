import json
import shutil
import unittest
from pathlib import Path
from uuid import uuid4

import pytest

from main import main
from src.modding.scaffold import scaffold_mod

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class TestModdingCli(unittest.TestCase):
    def setUp(self):
        self.project_root = PROJECT_ROOT / ".temp" / f"modding-cli-{uuid4().hex}"
        self.project_root.mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.project_root, ignore_errors=True)

    def test_create_scaffolds_a_minimal_mod_without_loading_the_gui(self):
        exit_code = main(
            [
                "mod",
                "create",
                "weather_pack",
                "--name",
                "Weather Pack",
                "--project-root",
                str(self.project_root),
            ]
        )

        self.assertEqual(exit_code, 0)
        mod_root = self.project_root / "modules" / "weather_pack"
        self.assertTrue((mod_root / "mod.toml").exists())
        self.assertTrue((mod_root / "registration.py").exists())
        systems_source = (mod_root / "systems.py").read_text(encoding="utf-8")
        compile(systems_source, str(mod_root / "systems.py"), "exec")
        self.assertIn('return "weather_pack.main"', systems_source)
        self.assertIn('return ["base.time"]', systems_source)

        self.assertEqual(
            main(
                [
                    "mod",
                    "create",
                    "weather_pack",
                    "--project-root",
                    str(self.project_root),
                ]
            ),
            2,
        )

    def test_create_rejects_non_importable_mod_ids(self):
        exit_code = main(
            [
                "mod",
                "create",
                "../unsafe",
                "--project-root",
                str(self.project_root),
            ]
        )

        self.assertEqual(exit_code, 2)
        self.assertFalse((self.project_root / "unsafe").exists())


def test_validate_external_module_and_declared_dependencies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project = tmp_path / "engine"
    configured = tmp_path / "configured"
    external = tmp_path / "external"

    scaffold_mod(project, "validator_builtin_fixture", dependencies=())
    scaffold_mod(
        configured,
        "validator_dependency_fixture",
        dependencies=["validator_builtin_fixture"],
    )
    scaffold_mod(
        external,
        "validator_requested_fixture",
        dependencies=["validator_dependency_fixture"],
    )
    # The CLI must use both configured search-root sources, selecting the
    # requested dependency stack instead of the profile's unrelated mod.
    (project / "mods.json").write_text(
        json.dumps(
            {
                "module_dirs": ["../configured/modules"],
                "active_mods": ["unrelated_fixture"],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("OPENPOWER_MOD_DIRS", "../external/modules")

    result = main(
        [
            "mod",
            "validate",
            "validator_requested_fixture",
            "--project-root",
            str(project),
        ]
    )

    output = capsys.readouterr()
    if result != 0:
        raise AssertionError(output.out + output.err)
    expected_lines = (
        "Module 'validator_requested_fixture' is valid.",
        "Load order: validator_builtin_fixture, validator_dependency_fixture, "
        "validator_requested_fixture",
        "Systems: 3",
    )
    for line in expected_lines:
        if line not in output.out:
            raise AssertionError(output.out)


if __name__ == "__main__":
    unittest.main()
