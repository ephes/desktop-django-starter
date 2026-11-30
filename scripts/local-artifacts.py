"""Stage local package artifacts before replacing a published directory."""

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

PACKAGE_NAMES = {
    "electron": "desktop-django-starter",
    "tauri": "desktop-django-starter-tauri",
}
PLATFORMS = {"macos": "macOS", "windows": "Windows", "linux": "Linux"}
CHECKSUM_LINE = re.compile(r"[0-9a-fA-F]{64}  ([^/\\]+)")


def package_cache(shell: str) -> Path:
    cache = Path("dist/github-actions")
    return cache / "tauri" if shell == "tauri" else cache


@contextmanager
def staged_directory(destination: Path):
    destination.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=f".{destination.name}-", dir=destination.parent))
    staged = work / "ready"
    previous = work / "previous"
    try:
        staged.mkdir()
        yield staged
        if destination.is_symlink() or (destination.exists() and not destination.is_dir()):
            raise ValueError(f"Expected a directory at {destination}")
        if destination.exists():
            destination.rename(previous)
        try:
            staged.rename(destination)
        except BaseException:
            if previous.exists():
                # If restoration also fails, leave the backup for recovery.
                previous.rename(destination)
            raise
    except BaseException:
        if not previous.exists():
            shutil.rmtree(work)
        raise
    else:
        shutil.rmtree(work)


def decimal_id(value: str) -> bool:
    return value.isascii() and value.isdecimal()


def download_package(shell: str, run_id: str) -> None:
    if not decimal_id(run_id):
        raise ValueError(f"Expected a decimal GitHub run ID, got {run_id!r}")
    destination = package_cache(shell) / run_id
    with staged_directory(destination) as staged:
        for platform in PLATFORMS:
            name = f"{PACKAGE_NAMES[shell]}-{platform}"
            for artifact in (name, f"{name}-checksums"):
                subprocess.run(
                    [
                        "gh",
                        "run",
                        "download",
                        run_id,
                        "--name",
                        artifact,
                        "--dir",
                        str(staged / platform),
                    ],
                    check=True,
                )
    label = "Tauri workflow" if shell == "tauri" else "workflow"
    print(f"Downloaded {label} artifacts to {destination.as_posix()}")
    for platform, label in PLATFORMS.items():
        print(f"{label + ':':8} {(destination / platform).as_posix()}")


def complete_package_run(shell: str, run: Path) -> bool:
    if run.is_symlink() or not run.is_dir():
        return False
    try:
        for platform in PLATFORMS:
            directory = run / platform
            manifest = directory / f"{PACKAGE_NAMES[shell]}-{platform}-sha256.txt"
            lines = manifest.read_text(encoding="utf-8").splitlines()
            # Tauri's macOS upload can contain both dmg/ and macos/ subdirectories.
            files = {
                path.name
                for path in directory.rglob("*")
                if path != manifest and path.is_file() and path.stat().st_size
            }
            if not lines:
                return False
            for line in lines:
                match = CHECKSUM_LINE.fullmatch(line)
                if not match or match[1] not in files:
                    return False
    except (OSError, UnicodeError):
        return False
    return True


def newest_package_run(shell: str) -> Path:
    cache = package_cache(shell)
    if cache.is_dir():
        runs = (run for run in cache.iterdir() if decimal_id(run.name))
        for run in sorted(runs, key=lambda path: (int(path.name), path.name), reverse=True):
            if complete_package_run(shell, run):
                return run
    raise ValueError(f"No complete downloaded package runs found under {cache.as_posix()}.")


def latest_package_run(shell: str) -> Path:
    cache = package_cache(shell)
    run_ids = []
    try:
        run_ids.append((cache / "latest").readlink().as_posix())
    except OSError:
        pass
    try:
        run_ids.append((cache / "latest-run.txt").read_text(encoding="ascii").strip())
    except (OSError, UnicodeError):
        pass
    for run_id in run_ids:
        if decimal_id(run_id) and complete_package_run(shell, cache / run_id):
            return cache / run_id
    return newest_package_run(shell)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    download = commands.add_parser("download")
    download.add_argument("shell", choices=PACKAGE_NAMES)
    download.add_argument("run_id")
    latest = commands.add_parser("latest")
    latest.add_argument("shell", choices=PACKAGE_NAMES)
    args = parser.parse_args()
    try:
        if args.command == "download":
            download_package(args.shell, args.run_id)
        else:
            print(latest_package_run(args.shell).as_posix())
    except subprocess.CalledProcessError as error:
        print(error, file=sys.stderr)
        return error.returncode
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
