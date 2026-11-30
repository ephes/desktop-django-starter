"""Stage local package artifacts before replacing a published directory."""

import argparse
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    download = commands.add_parser("download")
    download.add_argument("shell", choices=PACKAGE_NAMES)
    download.add_argument("run_id")
    args = parser.parse_args()
    try:
        download_package(args.shell, args.run_id)
    except subprocess.CalledProcessError as error:
        print(error, file=sys.stderr)
        return error.returncode
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
