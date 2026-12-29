"""Run the deterministic Stage 1 scaffold against small synthetic projects."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from django.core.management import call_command

ROOT = Path(__file__).resolve().parents[1]
SCAFFOLD = (
    ROOT / "skills/wrap-existing-django-in-electron-staged/scripts/scaffold-target.sh"
).as_posix()

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="The scaffold needs a POSIX shell")


def scaffold_project(
    repo: Path, project_dir: Path, files: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    project_dir.mkdir(parents=True, exist_ok=True)

    def run(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            args, cwd=project_dir, check=True, capture_output=True, text=True, timeout=60
        )

    call_command("startproject", "mysite", str(project_dir))
    for name, text in (files or {}).items():
        (project_dir / name).parent.mkdir(parents=True, exist_ok=True)
        (project_dir / name).write_text(text)
    run("git", "init", "-q", str(repo))
    run("git", "-C", str(repo), "add", "-A")
    identity = ("-c", "user.name=Test", "-c", "user.email=test@example.invalid")
    run("git", "-C", str(repo), *identity, "commit", "-q", "--no-verify", "-m", "Synthetic project")
    return run("bash", SCAFFOLD, str(repo))


URLPATTERNS = 'urlpatterns = [\n    path("admin/", admin.site.urls),\n]\n'


@pytest.mark.parametrize(
    "files",
    [
        {},
        {
            "mysite/urls.py": "from django.contrib import admin\n"
            "from django.http import (\n    Http404,\n    HttpResponse,\n)\n"
            "from django.urls import (\n    include,\n    path,\n)\n\n" + URLPATTERNS
        },
        {
            "mysite/urls.py": "from django.contrib import admin\n"
            "from django.http import HttpResponse  # noqa: F401\n"
            "from django.urls import path  # noqa: I001\n\n" + URLPATTERNS
        },
        {
            # Some, but not all, of the names the scaffold uses.
            "mysite/urls.py": "from django.contrib import admin\n"
            "from django.http import JsonResponse\n"
            "from django.urls import path\n\n" + URLPATTERNS
        },
    ],
    ids=["startproject", "multi-line", "comment", "partial"],
)
def test_scaffolded_project_passes_check(tmp_path: Path, files: dict[str, str]) -> None:
    scaffold_project(tmp_path, tmp_path, files)

    # Names used only inside the views would otherwise fail at the first request.
    names = "from mysite.urls import Http404, HttpRequest, HttpResponse, JsonResponse, re_path"
    for command in (["check"], ["shell", "-c", names]):
        result = subprocess.run(
            [sys.executable, "manage.py", *command],
            cwd=tmp_path,
            env={**os.environ, "DJANGO_SETTINGS_MODULE": "mysite.settings"},
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("extra_import", ["", "import os as _os\n", "import os  # noqa\n"])
def test_scaffolded_settings_can_use_os(tmp_path: Path, extra_import: str) -> None:
    repo = tmp_path / "repo"
    scaffold_project(
        repo,
        repo,
        {
            "mysite/settings.py": "from django.utils.translation import (\n"
            "    gettext_lazy as _,\n)\n" + extra_import + "\n"
            "MIDDLEWARE = [\n"
            '    "django.middleware.security.SecurityMiddleware",\n'
            '    "django.contrib.auth.middleware.AuthenticationMiddleware",\n'
            "]\n"
        },
    )

    source = (repo / "mysite" / "settings.py").read_text()
    settings: dict[str, object] = {}
    exec(compile(source, "settings.py", "exec"), settings)
    assert settings["DESKTOP_PACKAGED_RUNTIME"] is False


def test_ignored_local_data_is_neither_seed_nor_packaged(tmp_path: Path) -> None:
    result = scaffold_project(
        tmp_path,
        tmp_path / "example",
        {
            "../.gitignore": "db.sqlite3\nmedia/\n",
            "db.sqlite3": "local",
            "media/draft.txt": "local",
        },
    )

    django = json.loads((tmp_path / "electron" / "wrap-target.json").read_text())["django"]
    assert django["packagedRoots"] == ["example"]
    assert django["seedDatabasePath"] is None
    assert django["seedMediaPath"] is None
    assert "example/db.sqlite3" in result.stderr
    assert "example/media" in result.stderr
    # Staging copies from the filtered source tree, never from the checkout.
    stager = (tmp_path / "electron" / "scripts" / "stage-backend.cjs").read_text()
    assert 'path.join(sourceRoot, "example")' in stager
    assert "cpSync(path.join(repoRoot" not in stager
    for helper in re.findall(r'require\("\./([^"]+)"\)', stager):
        assert (tmp_path / "electron" / "scripts" / helper).is_file(), helper


def test_interrupted_seed_database_copy_is_repeated(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    project_dir = repo / "example"
    scaffold_project(repo, project_dir, {"db.sqlite3": "complete seed"})
    data = tmp_path / "data"
    cut_off = (
        "import os, shutil\n"
        "def cut_off(source, target, **kwargs):\n"
        "    open(target, 'w').write('comp'); os._exit(0)\n"
        "shutil.copy2 = cut_off\n"
    )

    for setup in (cut_off, ""):
        subprocess.run(
            [sys.executable, "-c", setup + "import django; django.setup()"],
            cwd=project_dir,
            env={
                **os.environ,
                "DESKTOP_DJANGO_BUNDLE_DIR": str(repo),
                "DESKTOP_DJANGO_APP_DATA_DIR": str(data),
                "DJANGO_SETTINGS_MODULE": "mysite.packaged_settings",
            },
            check=True,
            timeout=60,
        )
        if setup:
            assert not (data / "app.sqlite3").exists()

    assert (data / "app.sqlite3").read_text() == "complete seed"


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


@pytest.mark.parametrize("extra", [{}, {"src/plugin.py": ""}], ids=["root", "root-and-src"])
def test_seed_data_next_to_manage_py_reaches_the_first_start(
    tmp_path: Path, extra: dict[str, str]
) -> None:
    repo = tmp_path / "repo"
    scaffold_project(
        repo, repo, {"db.sqlite3": "committed seed", "media/uploads/logo.txt": "seed", **extra}
    )
    # Staging copies the project files before its first uv call. Keep that tree
    # and stop there: the rest downloads a Python runtime.
    bundle = tmp_path / "bundle"
    uv = tmp_path / "bin" / "uv"
    uv.parent.mkdir()
    uv.write_text('#!/bin/sh\ncp -R "$(dirname "$6")/backend" "$BUNDLE"\nexit 3\n')
    uv.chmod(0o755)
    (repo / "db.sqlite3").write_text("changed by local use")
    result = subprocess.run(
        ["node", "electron/scripts/stage-backend.cjs"],
        cwd=repo,
        env={
            **os.environ,
            "BUNDLE": str(bundle),
            "PATH": f"{uv.parent}{os.pathsep}{os.environ['PATH']}",
        },
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 3, result.stderr

    data = tmp_path / "data"
    subprocess.run(
        [sys.executable, "-c", "import django; django.setup()"],
        cwd=repo,
        env={
            **os.environ,
            "DESKTOP_DJANGO_BUNDLE_DIR": str(bundle),
            "DESKTOP_DJANGO_APP_DATA_DIR": str(data),
            "DJANGO_SETTINGS_MODULE": "mysite.packaged_settings",
        },
        check=True,
        timeout=60,
    )
    assert (data / "app.sqlite3").read_text() == "committed seed"
    assert (data / "media" / "uploads" / "logo.txt").read_text() == "seed"
