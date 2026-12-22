import base64
import csv
import gzip
import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import zipfile
from contextlib import closing
from io import BytesIO, StringIO
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLATFORMS = ("macos", "windows", "linux")


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    if os.name == "nt" or not shutil.which("just"):
        pytest.skip("recipe probes require just with a POSIX shell")
    shutil.copyfile(ROOT / "justfile", tmp_path / "justfile")
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    helper = ROOT / "scripts" / "local-artifacts.py"
    if helper.exists():
        shutil.copyfile(helper, scripts / helper.name)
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
    return subprocess.run(["just", *args], cwd=checkout, capture_output=True, text=True, timeout=30)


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
import hashlib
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
    payload = b"new artifact"
    fault = os.environ.get("PACKAGE_FAULT") if "-macos" in name else None
    if name.endswith("-checksums"):
        base = name.removesuffix("-checksums")
        digest = hashlib.sha256(payload).hexdigest()
        (target / (base + "-sha256.txt")).write_text(digest + "  " + base + chr(10))
    else:
        directories = ("dmg", "macos") if fault == "duplicate" else (".",)
        for directory in directories:
            (target / directory).mkdir(exist_ok=True)
            (target / directory / name).write_bytes(b"damaged" if fault == "digest" else payload)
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


def test_failed_download_keeps_published_run(checkout, package, fake_gh, monkeypatch):
    recipe, cache = package
    old = cache / "100"
    old.mkdir(parents=True)
    (old / "previous").write_bytes(b"previous run")
    monkeypatch.setenv("FAIL_ARTIFACT", "linux-checksums")

    result = run_just(checkout, f"{recipe}-download", "100")

    assert result.returncode != 0
    assert {p.name: p.read_bytes() for p in old.iterdir()} == {"previous": b"previous run"}
    assert list(cache.iterdir()) == [old]

    result = run_just(checkout, f"{recipe}-download", "101")

    assert result.returncode != 0
    assert list(cache.iterdir()) == [old]

    monkeypatch.delenv("FAIL_ARTIFACT")
    result = run_just(checkout, f"{recipe}-download", "100")

    assert result.returncode == 0, result.stderr
    assert {p.name for p in old.iterdir()} == set(PLATFORMS)
    prefix = "desktop-django-starter" + ("-tauri" if recipe.endswith("-tauri") else "")
    for platform in PLATFORMS:
        assert {p.name for p in (old / platform).iterdir()} == {
            f"{prefix}-{platform}",
            f"{prefix}-{platform}-sha256.txt",
        }
    assert list(cache.iterdir()) == [old]


def test_download_latest_uses_text_receipt_without_symlinks(checkout, package, fake_gh):
    recipe, cache = package
    stub(checkout, "ln", "raise SystemExit(1)")

    result = run_just(checkout, f"{recipe}-download-latest", "main")

    assert result.returncode == 0, result.stderr
    assert (cache / "latest-run.txt").read_text() == "100\n"
    assert not (cache / "latest").is_symlink()
    result = run_just(checkout, f"{recipe}-latest-path")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == str((cache / "100").relative_to(checkout))


def seed_complete_run(run, recipe):
    prefix = "desktop-django-starter" + ("-tauri" if recipe.endswith("-tauri") else "")
    for platform in PLATFORMS:
        platform_dir = run / platform
        name = f"{prefix}-{platform}"
        artifact_dir = platform_dir
        if recipe.endswith("-tauri") and platform == "macos":
            artifact_dir /= "dmg"
        artifact_dir.mkdir(parents=True)
        payload = b"example installer"
        (artifact_dir / f"{name}.bin").write_bytes(payload)
        digest = hashlib.sha256(payload).hexdigest()
        (platform_dir / f"{name}-sha256.txt").write_text(f"{digest}  {name}.bin\n")


@pytest.mark.parametrize("fault", ["digest", "duplicate"])
def test_invalid_download_keeps_verified_run(checkout, package, fake_gh, monkeypatch, fault):
    recipe, cache = package
    old = cache / "100"
    seed_complete_run(old, recipe)
    before = {p.relative_to(old): p.read_bytes() for p in old.rglob("*") if p.is_file()}
    (cache / "latest").symlink_to("100")
    (cache / "latest-run.txt").write_text("100\n")
    monkeypatch.setenv("PACKAGE_FAULT", fault)

    result = run_just(checkout, f"{recipe}-download-latest", "main")

    assert result.returncode != 0
    assert {"digest": "Checksum mismatch", "duplicate": "Ambiguous artifact basename"}[fault] in (
        result.stderr
    )
    assert "Downloaded" not in result.stdout
    assert {p.relative_to(old): p.read_bytes() for p in old.rglob("*") if p.is_file()} == before
    assert (cache / "latest").readlink() == Path("100")
    assert (cache / "latest-run.txt").read_text() == "100\n"
    assert {p.name for p in cache.iterdir()} == {"100", "latest", "latest-run.txt"}


def assert_latest_path(checkout, recipe, expected):
    result = run_just(checkout, f"{recipe}-latest-path")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == str(expected.relative_to(checkout))


def test_latest_path_chooses_newest_complete_decimal_run(checkout, package):
    recipe, cache = package
    for run in ("99", "100", "999.partial", "101"):
        seed_complete_run(cache / run, recipe)
    next((cache / "101" / "linux").glob("*.bin")).unlink()
    (cache / "102").symlink_to("99", target_is_directory=True)

    assert_latest_path(checkout, recipe, cache / "100")


def test_latest_path_recovers_stale_pointers(checkout, package):
    recipe, cache = package
    for run in ("98", "99", "100", "101"):
        seed_complete_run(cache / run, recipe)
    next((cache / "101" / "linux").glob("*.bin")).unlink()
    pointer = cache / "latest"
    pointer.symlink_to("98")
    receipt = cache / "latest-run.txt"
    receipt.write_text("99\n")
    assert_latest_path(checkout, recipe, cache / "98")

    pointer.unlink()
    pointer.symlink_to("999")
    assert_latest_path(checkout, recipe, cache / "99")

    pointer.unlink()
    pointer.symlink_to("101")
    assert_latest_path(checkout, recipe, cache / "99")

    for stale_id in ("999", "101", "../100", ""):
        receipt.write_text(stale_id + "\n")
        assert_latest_path(checkout, recipe, cache / "100")


def test_latest_path_skips_run_with_bad_digest(checkout, package):
    recipe, cache = package
    for run_id in ("99", "100"):
        seed_complete_run(cache / run_id, recipe)
    (cache / "latest").symlink_to("100")
    (cache / "latest-run.txt").write_text("100\n")
    next((cache / "100" / "linux").glob("*.bin")).write_bytes(b"damaged installer")

    assert_latest_path(checkout, recipe, cache / "99")


def test_latest_path_reports_when_no_complete_run_exists(checkout, package):
    recipe, cache = package
    (cache / "100").mkdir(parents=True)
    (cache / "latest").symlink_to("100")
    (cache / "latest-run.txt").write_text("99\n")

    result = run_just(checkout, f"{recipe}-latest-path")

    assert result.returncode != 0
    assert not result.stdout
    assert "No complete downloaded package runs" in result.stderr


def test_clean_preserves_demo_database(checkout):
    database = checkout / "db.sqlite3"
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("CREATE TABLE demo (name TEXT)")
        connection.execute("INSERT INTO demo VALUES ('Synthetic pony')")
    outputs = [checkout / path for path in ("build", "dist", "docs/_build", ".stage")]
    for output in outputs:
        output.mkdir(parents=True)
        (output / "generated.txt").write_text("build output")

    result = run_just(checkout, "clean")

    assert result.returncode == 0, result.stderr
    assert database.is_file()
    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute("SELECT name FROM demo").fetchall() == [("Synthetic pony",)]
    assert all(not output.exists() for output in outputs)


def write_cli_distributions(directory, version):
    directory.mkdir(parents=True)
    stem = f"desktop_django_starter-{version}"
    metadata = f"Metadata-Version: 2.1\nName: desktop-django-starter\nVersion: {version}\n"
    files = {
        "dds/__init__.py": f'VERSION = "{version}"\n'.encode(),
        "dds/with,comma.txt": b"",
        f"{stem}.dist-info/METADATA": metadata.encode(),
        f"{stem}.dist-info/WHEEL": b"Wheel-Version: 1.0\nTag: py3-none-any\n",
    }
    record = f"{stem}.dist-info/RECORD"
    with zipfile.ZipFile(directory / f"{stem}-py3-none-any.whl", "w") as wheel:
        wheel.writestr("dds/", b"")
        inventory = StringIO()
        writer = csv.writer(inventory)
        for name, payload in files.items():
            wheel.writestr(name, payload)
            digest = base64.urlsafe_b64encode(hashlib.sha256(payload).digest()).decode()
            writer.writerow((name, f"sha256={digest.rstrip('=')}", len(payload)))
        writer.writerow((record, "", ""))
        wheel.writestr(record, inventory.getvalue())
    with tarfile.open(directory / f"{stem}.tar.gz", "w:gz") as sdist:
        payload = metadata.encode()
        member = tarfile.TarInfo(f"{stem}/PKG-INFO")
        member.size = len(payload)
        sdist.addfile(member, BytesIO(payload))
        payload = b"version = '" + version.encode() + b"'\n"
        for name in ("_assets/asset.txt", "__init__.py"):
            member = tarfile.TarInfo(f"{stem}/src/dds/{name}")
            member.size = len(payload)
            sdist.addfile(member, BytesIO(payload))


def change_wheel_record(wheel, failure):
    with zipfile.ZipFile(wheel) as archive:
        files = {member.filename: archive.read(member) for member in archive.infolist()}
    record = next(name for name in files if name.endswith(".dist-info/RECORD"))
    rows = list(csv.reader(StringIO(files[record].decode())))
    match failure:
        case "wheel-digest":
            # Same length as the recorded member. Rewriting the ZIP updates its CRC.
            files["dds/__init__.py"] = files["dds/__init__.py"].replace(b"2.0", b"3.0")
        case "wheel-size":
            rows[0][2] = str(int(rows[0][2]) + 1)
        case "wheel-unlisted":
            rows.pop(0)
        case "wheel-duplicate":
            rows.insert(0, rows[0])
        case "wheel-unknown":
            rows[0][0] = "absent.txt"
    inventory = StringIO()
    csv.writer(inventory).writerows(rows)
    files[record] = inventory.getvalue().encode()
    with zipfile.ZipFile(wheel, "w") as archive:
        for name, payload in files.items():
            archive.writestr(name, payload)
    with zipfile.ZipFile(wheel) as archive:
        assert archive.testzip() is None


@pytest.mark.parametrize(
    "failure",
    [
        "build-error",
        "missing-sdist",
        "broken-sdist",
        "truncated-member",
        "bad-header",
        "bad-crc",
        "wheel-digest",
        "wheel-size",
        "wheel-unlisted",
        "wheel-duplicate",
        "wheel-unknown",
    ],
)
def test_cli_build_keeps_last_valid_distributions(checkout, monkeypatch, failure):
    cli = checkout / "cli"
    published = cli / "dist"
    write_cli_distributions(published, "1.0")
    write_cli_distributions(cli / "fixtures", "2.0")
    wheel = next((cli / "fixtures").glob("*.whl"))
    complete_wheel = wheel.read_bytes()
    if failure.startswith("wheel-"):
        change_wheel_record(wheel, failure)
    sdist = next((cli / "fixtures").glob("*.tar.gz"))
    complete_sdist = sdist.read_bytes()
    if failure in {"truncated-member", "bad-header"}:
        with tarfile.open(sdist, "r:gz") as archive:
            late_member = archive.getmembers()[-1]
        raw_tar = gzip.decompress(complete_sdist)
        if failure == "truncated-member":
            raw_tar = raw_tar[: late_member.offset_data + late_member.size - 1]
        else:
            raw_tar = raw_tar[: late_member.offset] + b"X" + raw_tar[late_member.offset + 1 :]
        sdist.write_bytes(gzip.compress(raw_tar))
    elif failure == "bad-crc":
        broken_sdist = bytearray(complete_sdist)
        broken_sdist[-8] ^= 1  # The gzip trailer starts with the CRC32.
        sdist.write_bytes(broken_sdist)
    old = {path.name: path.read_bytes() for path in published.iterdir()}
    monkeypatch.setenv("RECIPE_REAL_UV", shutil.which("uv"))
    monkeypatch.setenv("CLI_BUILD_FAILURE", failure)
    stub(
        checkout,
        "uv",
        """
import os
import shutil
import sys
from pathlib import Path

args = sys.argv[1:]
if args[:2] == ["run", "python"]:
    sys.exit(0)  # Asset sync is independent of distribution publication.
if args[0] != "build":
    os.execv(os.environ["RECIPE_REAL_UV"], sys.argv)

assert "VIRTUAL_ENV" not in os.environ
failure = os.environ.get("CLI_BUILD_FAILURE")
output = Path(args[args.index("--out-dir") + 1]) if "--out-dir" in args else Path("dist")
output.mkdir(parents=True, exist_ok=True)
if "--no-create-gitignore" not in args:
    (output / ".gitignore").write_text("*")
shutil.copy(next(Path("fixtures").glob("*.whl")), output)
if failure == "build-error":
    sys.exit(17)
sdist = next(Path("fixtures").glob("*.tar.gz"))
if failure == "broken-sdist":
    (output / sdist.name).write_text("broken archive")
elif failure != "missing-sdist":
    shutil.copy(sdist, output)
""",
    )

    result = run_just(checkout, "cli-build")

    assert {path.name: path.read_bytes() for path in published.iterdir()} == old
    assert result.returncode != 0
    if failure.startswith("wheel-"):
        assert "CLI wheel RECORD" in result.stderr
    target = checkout / "installed"
    install = subprocess.run(
        [
            os.environ["RECIPE_REAL_UV"],
            "pip",
            "install",
            "--offline",
            "--no-deps",
            "--target",
            str(target),
            str(next(published.glob("*.whl"))),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert install.returncode == 0, install.stderr
    assert (target / "dds" / "__init__.py").read_text() == 'VERSION = "1.0"\n'

    sdist.write_bytes(complete_sdist)
    wheel.write_bytes(complete_wheel)
    monkeypatch.delenv("CLI_BUILD_FAILURE")

    def git(*args):
        identity = ("-c", "user.name=Test", "-c", "user.email=test@example.invalid")
        subprocess.run(["git", *identity, *args], cwd=checkout, check=True)

    # Staging the package sources in git is not enough to publish them.
    git("init", "-q")
    git("commit", "-q", "--no-verify", "--allow-empty", "-m", "Synthetic start")
    (cli / "src" / "dds").mkdir(parents=True)
    (cli / "src" / "dds" / "__init__.py").touch()
    (checkout / "asset.txt").touch()
    git("add", "cli/src", "asset.txt")
    result = run_just(checkout, "cli-build")

    assert result.returncode != 0
    names = "src/dds/__init__.py, src/dds/_assets/asset.txt"
    assert f"Files in the CLI package but not in the last commit: {names}." in result.stderr
    assert {path.name: path.read_bytes() for path in published.iterdir()} == old

    git("commit", "-q", "--no-verify", "-m", "Synthetic sources")
    result = run_just(checkout, "cli-build")

    assert result.returncode == 0, result.stderr
    assert {path.name: path.read_bytes() for path in published.iterdir()} == {
        path.name: path.read_bytes() for path in (cli / "fixtures").iterdir()
    }
    assert set(cli.iterdir()) == {published, cli / "fixtures", cli / "src"}
    assert not list(checkout.glob(".dist-*"))
