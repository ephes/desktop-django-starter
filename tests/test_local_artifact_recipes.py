import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLATFORMS = ("macos", "windows", "linux")


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    if os.name == "nt" or not shutil.which("just"):
        pytest.skip("recipe probes require just with a POSIX shell")
    shutil.copyfile(ROOT / "justfile", tmp_path / "justfile")
    tools = tmp_path / "bin"
    tools.mkdir()
    monkeypatch.setenv("PATH", os.pathsep.join((str(tools), os.environ["PATH"])))
    monkeypatch.setenv("RECIPE_TEST_PYTHON", sys.executable)
    return tmp_path


def stub(checkout, name, code):
    launcher = checkout / "bin" / name
    launcher.write_text('#!/bin/sh\nexec "$RECIPE_TEST_PYTHON" "$0.py" "$@"\n')
    launcher.chmod(0o755)
    launcher.with_suffix(".py").write_text(code)


def run_just(checkout, *args):
    return subprocess.run(
        ["just", *args], cwd=checkout, capture_output=True, text=True, timeout=30
    )


@pytest.fixture(params=["electron", "tauri"])
def package(request, checkout):
    recipe = "github-package"
    cache = checkout / "dist" / "github-actions"
    if request.param == "tauri":
        recipe += "-tauri"
        cache /= "tauri"
    return recipe, cache


@pytest.fixture
def fake_gh(checkout):
    stub(
        checkout,
        "gh",
        """
import os
import sys
from pathlib import Path

if sys.argv[1:3] == ["run", "list"]:
    print("100")
else:
    assert sys.argv[1:3] == ["run", "download"]
    name = sys.argv[5]
    if name.endswith(os.environ.get("FAIL_ARTIFACT", "/")):
        sys.exit(17)
    target = Path(sys.argv[7])
    target.mkdir(parents=True, exist_ok=True)
    (target / name).write_text("new artifact")
""",
    )


@pytest.mark.parametrize("latest", [False, True])
def test_package_download_propagates_failure(checkout, package, fake_gh, monkeypatch, latest):
    recipe, cache = package
    cache.mkdir(parents=True)
    pointer = cache / "latest"
    pointer.symlink_to("99")
    receipt = cache / "latest-run.txt"
    receipt.write_text("99\n")
    monkeypatch.setenv("FAIL_ARTIFACT", "macos-checksums")

    args = (f"{recipe}-download-latest", "main") if latest else (f"{recipe}-download", "100")
    result = run_just(checkout, *args)

    assert result.returncode != 0
    assert "Downloaded" not in result.stdout
    assert "Latest downloaded path" not in result.stdout
    assert pointer.readlink() == Path("99")
    assert receipt.read_text() == "99\n"
