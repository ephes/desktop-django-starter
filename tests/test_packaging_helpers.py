from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_write_checksums_cli_writes_sha256_manifest(tmp_path: Path) -> None:
    first = tmp_path / "desktop-django-starter-a.dmg"
    second = tmp_path / "desktop-django-starter-b.dmg"
    first.write_bytes(b"first artifact\n")
    second.write_bytes(b"second artifact\n")
    output = tmp_path / "checksums.txt"

    completed = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "write-checksums.py"),
            "--glob",
            str(tmp_path / "*.dmg"),
            "--output",
            str(output),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    lines = output.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert lines[0].endswith("  desktop-django-starter-a.dmg")
    assert lines[1].endswith("  desktop-django-starter-b.dmg")
    assert all(len(line.split("  ")[0]) == 64 for line in lines)
    assert "Wrote" in completed.stdout


def test_prune_bundled_python_runtime_removes_tk_and_idle_artifacts(tmp_path: Path) -> None:
    python_root = tmp_path / "python"
    idle_binary = python_root / "bin" / "idle3.14"
    tkinter_package = python_root / "lib" / "python3.14" / "tkinter" / "__init__.py"
    idlelib_package = python_root / "lib" / "python3.14" / "idlelib" / "__init__.py"
    dynload_name = "_tkinter.cpython-314-x86_64-linux-gnu.so"
    dynload_extension = python_root / "lib" / "python3.14" / "lib-dynload" / dynload_name
    tcl_library = python_root / "lib" / "libtcl9.0.so"
    tcl_tree = python_root / "lib" / "tcl9.0" / "init.tcl"
    unrelated = python_root / "lib" / "python3.14" / "site-packages" / "django" / "__init__.py"

    for path in [
        idle_binary,
        tkinter_package,
        idlelib_package,
        dynload_extension,
        tcl_library,
        tcl_tree,
        unrelated,
    ]:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("placeholder", encoding="utf-8")

    completed = subprocess.run(
        [
            "node",
            "-e",
            (
                "const { pruneBundledPythonRuntime } = require(process.argv[1]); "
                "const removed = pruneBundledPythonRuntime(process.argv[2]); "
                "process.stdout.write(JSON.stringify(removed));"
            ),
            str(ROOT / "scripts" / "prune-bundled-python-runtime.cjs"),
            str(python_root),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    removed = json.loads(completed.stdout)

    assert "bin/idle3.14" in removed
    assert "lib/libtcl9.0.so" in removed
    assert not idle_binary.exists()
    assert not tkinter_package.exists()
    assert not idlelib_package.exists()
    assert not dynload_extension.exists()
    assert not tcl_library.exists()
    assert not tcl_tree.exists()
    assert unrelated.exists()


def _run_prune(python_root: Path) -> list[str]:
    completed = subprocess.run(
        [
            "node",
            "-e",
            (
                "const helpers = require(process.argv[1]); "
                "const removed = helpers.pruneBundledPythonRuntime(process.argv[2]); "
                "helpers.assertNoBundledPythonInstallers(process.argv[2]); "
                "process.stdout.write(JSON.stringify(removed));"
            ),
            str(ROOT / "scripts" / "prune-bundled-python-runtime.cjs"),
            str(python_root),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(completed.stdout)


def test_prune_bundled_python_runtime_removes_pip_and_ensurepip_posix(tmp_path: Path) -> None:
    python_root = tmp_path / "python"
    stdlib = python_root / "lib" / "python3.14"
    installers = [
        python_root / "bin" / "pip",
        python_root / "bin" / "pip3",
        python_root / "bin" / "pip3.14",
        stdlib / "ensurepip" / "_bundled" / "pip-26.2.1-py3-none-any.whl",
        stdlib / "site-packages" / "pip" / "_vendor" / "certifi" / "cacert.pem",
        stdlib / "site-packages" / "pip-26.2.1.dist-info" / "METADATA",
    ]
    kept = [
        python_root / "bin" / "python3.14",
        python_root / "bin" / "pipeline-tool",
        stdlib / "site-packages" / "django" / "__init__.py",
        stdlib / "site-packages" / "pipdeptree" / "__init__.py",
        stdlib / "venv" / "__init__.py",
    ]
    for path in [*installers, *kept]:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("placeholder", encoding="utf-8")

    removed = _run_prune(python_root)

    assert "lib/python3.14/ensurepip" in removed
    assert "lib/python3.14/site-packages/pip" in removed
    assert "bin/pip3.14" in removed
    assert all(not path.exists() for path in installers)
    assert all(path.exists() for path in kept)


def test_prune_bundled_python_runtime_removes_pip_and_ensurepip_windows(tmp_path: Path) -> None:
    python_root = tmp_path / "python"
    stdlib = python_root / "Lib"
    (stdlib / "os.py").parent.mkdir(parents=True)
    (stdlib / "os.py").write_text("placeholder", encoding="utf-8")
    installers = [
        python_root / "Scripts" / "pip.exe",
        python_root / "Scripts" / "pip3.14.exe",
        stdlib / "ensurepip" / "__init__.py",
        stdlib / "site-packages" / "pip" / "__init__.py",
        stdlib / "site-packages" / "pip-26.0.1.dist-info" / "RECORD",
    ]
    for path in installers:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("placeholder", encoding="utf-8")

    _run_prune(python_root)

    assert all(not path.exists() for path in installers)
    assert (stdlib / "os.py").exists()


def test_installer_guard_rejects_a_runtime_that_still_ships_pip(tmp_path: Path) -> None:
    leftover = tmp_path / "python" / "lib" / "python3.14" / "site-packages" / "pip"
    leftover.mkdir(parents=True)

    completed = subprocess.run(
        [
            "node",
            "-e",
            ("require(process.argv[1]).assertNoBundledPythonInstallers(process.argv[2]);"),
            str(ROOT / "scripts" / "prune-bundled-python-runtime.cjs"),
            str(tmp_path / "python"),
        ],
        capture_output=True,
        text=True,
    )

    assert completed.returncode != 0
    assert "lib/python3.14/site-packages/pip" in completed.stderr


def test_stage_backend_installs_only_frozen_locked_runtime_dependencies() -> None:
    stager = (ROOT / "scripts" / "stage-backend.cjs").read_text(encoding="utf-8")

    for fragment in [
        '"export",\n      "--frozen",\n      "--no-dev",\n      "--no-emit-project"',
        '"--require-hashes", "--requirement", requirementsPath',
        '"--reinstall", "--no-deps", wheelPath',
        '["pip", "check", "--python", pythonExecutable]',
        'assertNoBundledPythonInstallers(path.join(backendRoot, "python"));',
    ]:
        assert fragment in stager


def test_bundled_python_version_is_pinned_to_a_patch_release() -> None:
    helper = (ROOT / "scripts" / "bundled-python.cjs").read_text(encoding="utf-8")

    assert 'const DEFAULT_BUNDLED_PYTHON_VERSION = "3.14.8";' in helper
