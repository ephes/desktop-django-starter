"""Run the deterministic Stage 1 scaffold against small synthetic projects."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCAFFOLD = (
    ROOT / "skills/wrap-existing-django-in-electron-staged/scripts/scaffold-target.sh"
).as_posix()

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="The scaffold needs a POSIX shell")


def scaffold_project(repo: Path, project_dir: Path) -> None:
    project_dir.mkdir(parents=True, exist_ok=True)

    def run(*args: str) -> None:
        subprocess.run(args, cwd=project_dir, check=True, capture_output=True, timeout=60)

    run(sys.executable, "-m", "django", "startproject", "mysite", ".")
    run("git", "init", "-q", str(repo))
    run("git", "-C", str(repo), "add", "-A")
    identity = ("-c", "user.name=Test", "-c", "user.email=test@example.invalid")
    run("git", "-C", str(repo), *identity, "commit", "-q", "--no-verify", "-m", "Synthetic project")
    run("bash", SCAFFOLD, str(repo))


def test_scaffolded_startproject_passes_check(tmp_path: Path) -> None:
    scaffold_project(tmp_path, tmp_path)

    result = subprocess.run(
        [sys.executable, "manage.py", "check"],
        cwd=tmp_path,
        env={**os.environ, "DJANGO_SETTINGS_MODULE": "mysite.settings"},
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr


def test_seed_media_never_replace_user_files(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    project_dir = repo / "example"
    seed = project_dir / "media" / "uploads"
    seed.mkdir(parents=True)
    for name in ("logo.txt", "photo.txt", "late.txt"):
        (seed / name).write_text("seed")
    scaffold_project(repo, project_dir)
    uploads = tmp_path / "data" / "media" / "uploads"

    def start(*, interrupt: bool = False) -> None:
        # The copy runs while the packaged settings load, in every process.
        setup = "import django; django.setup()"
        if interrupt:
            setup = (
                "import os, shutil; copy = shutil.copy2\n"
                "def cut_off(source, target, **kwargs):\n"
                "    if os.path.basename(source) != 'late.txt':\n"
                "        return copy(source, target, **kwargs)\n"
                "    open(target, 'w').write('se'); os._exit(0)\n"
                "shutil.copy2 = cut_off\n" + setup
            )
        subprocess.run(
            [sys.executable, "-c", setup],
            cwd=project_dir,
            env={
                **os.environ,
                "DESKTOP_DJANGO_BUNDLE_DIR": str(repo),
                "DESKTOP_DJANGO_APP_DATA_DIR": str(tmp_path / "data"),
                "DJANGO_SETTINGS_MODULE": "mysite.packaged_settings",
            },
            check=True,
            timeout=60,
        )

    # An interrupted first copy is completed without touching existing files.
    start(interrupt=True)
    uploads.mkdir(parents=True, exist_ok=True)
    (uploads / "logo.txt").write_text("user")
    start()
    assert (uploads / "logo.txt").read_text() == "user"
    assert (uploads / "photo.txt").read_text() == "seed"
    assert (uploads / "late.txt").read_text() == "seed"

    (uploads / "photo.txt").unlink()
    start()
    assert (uploads / "logo.txt").read_text() == "user"
    assert not (uploads / "photo.txt").exists()
