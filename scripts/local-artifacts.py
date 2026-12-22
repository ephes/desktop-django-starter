"""Stage local package artifacts before replacing a published directory."""

import argparse
import base64
import csv
import gzip
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
import zlib
from collections import defaultdict
from contextlib import contextmanager
from io import TextIOWrapper
from pathlib import Path

PACKAGE_NAMES = {
    "electron": "desktop-django-starter",
    "tauri": "desktop-django-starter-tauri",
}
PLATFORMS = {"macos": "macOS", "windows": "Windows", "linux": "Linux"}
CHECKSUM_LINE = re.compile(r"([0-9a-fA-F]{64})  ([^/\\]+)")
WHEEL_HASHES = {
    "sha256",
    "sha384",
    "sha512",
    "sha3_256",
    "sha3_384",
    "sha3_512",
    "blake2s",
    "blake2b",
}


def package_cache(shell: str) -> Path:
    cache = Path("dist/github-actions")
    return cache / "tauri" if shell == "tauri" else cache


@contextmanager
def staged_directory(destination: Path, *, work_parent: Path | None = None):
    destination.parent.mkdir(parents=True, exist_ok=True)
    work = Path(
        tempfile.mkdtemp(prefix=f".{destination.name}-", dir=work_parent or destination.parent)
    )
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


def digest_stream(source, algorithm: str) -> bytes:
    digest = hashlib.new(algorithm)
    while chunk := source.read(1024 * 1024):
        digest.update(chunk)
    return digest.digest()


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
        validate_package_run(shell, staged)
    label = "Tauri workflow" if shell == "tauri" else "workflow"
    print(f"Downloaded {label} artifacts to {destination.as_posix()}")
    for platform, label in PLATFORMS.items():
        print(f"{label + ':':8} {(destination / platform).as_posix()}")


def validate_platform_checksums(directory: Path, manifest: Path) -> None:
    if directory.is_symlink() or manifest.is_symlink() or not manifest.is_file():
        raise ValueError(f"Missing regular checksum manifest: {manifest}")
    lines = manifest.read_text(encoding="utf-8").splitlines()
    if not lines:
        raise ValueError(f"Empty checksum manifest: {manifest}")

    # Tauri's macOS upload can contain both dmg/ and macos/ subdirectories.
    files: dict[str, list[Path]] = defaultdict(list)
    for path in directory.rglob("*"):
        if path != manifest and path.is_file():
            files[path.name].append(path)

    seen: set[str] = set()
    for number, line in enumerate(lines, 1):
        match = CHECKSUM_LINE.fullmatch(line)
        if not match:
            raise ValueError(f"Invalid checksum entry in {manifest}:{number}")
        expected, name = match.groups()
        if name in seen:
            raise ValueError(f"Duplicate checksum entry in {manifest}: {name}")
        seen.add(name)
        matches = files.get(name, [])
        if len(matches) > 1:
            raise ValueError(f"Ambiguous artifact basename in {directory}: {name}")
        if not matches or matches[0].is_symlink() or not matches[0].stat().st_size:
            raise ValueError(f"Missing or empty artifact in {directory}: {name}")
        with matches[0].open("rb") as source:
            actual = digest_stream(source, "sha256").hex()
        if actual != expected.lower():
            raise ValueError(f"Checksum mismatch for {matches[0]}")


def validate_package_run(shell: str, run: Path) -> None:
    if run.is_symlink() or not run.is_dir():
        raise ValueError(f"Expected a package run directory: {run}")
    for platform in PLATFORMS:
        directory = run / platform
        manifest = directory / f"{PACKAGE_NAMES[shell]}-{platform}-sha256.txt"
        validate_platform_checksums(directory, manifest)


def complete_package_run(shell: str, run: Path) -> bool:
    try:
        validate_package_run(shell, run)
    except (OSError, ValueError):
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


def validate_wheel_record(archive: zipfile.ZipFile, record: str) -> None:
    files = [member for member in archive.infolist() if not member.is_dir()]
    remaining = {member.filename: member for member in files}
    if len(remaining) != len(files):
        raise ValueError("Duplicate CLI wheel member in RECORD inventory.")
    # Legacy signatures are ZIP members excluded from RECORD by the wheel format.
    remaining.pop(f"{record}.jws", None)
    remaining.pop(f"{record}.p7s", None)
    with TextIOWrapper(archive.open(record), encoding="utf-8", newline="") as inventory:
        for row in csv.reader(inventory, strict=True):
            if len(row) != 3:
                raise ValueError("Expected three fields in CLI wheel RECORD row.")
            name, checksum, size = row
            member = remaining.pop(name, None)
            if member is None:
                raise ValueError(f"Unexpected or duplicate CLI wheel RECORD entry: {name}")
            if (name != record or size) and (
                not size.isascii() or not size.isdecimal() or int(size) != member.file_size
            ):
                raise ValueError(f"CLI wheel RECORD size mismatch: {name}")
            if name == record:
                if checksum:
                    raise ValueError("CLI wheel RECORD must omit its own hash.")
                continue

            algorithm, separator, expected = checksum.partition("=")
            if not separator or algorithm not in WHEEL_HASHES:
                raise ValueError(f"Missing or unsupported CLI wheel RECORD hash: {name}")
            with archive.open(member) as source:
                actual = base64.urlsafe_b64encode(digest_stream(source, algorithm))
                if source.tell() != member.file_size:
                    raise ValueError(f"CLI wheel RECORD size mismatch: {name}")
            if actual.rstrip(b"=").decode("ascii") != expected:
                raise ValueError(f"CLI wheel RECORD hash mismatch: {name}")
        if inventory.buffer.tell() != archive.getinfo(record).file_size:
            raise ValueError(f"CLI wheel RECORD size mismatch: {record}")
    if remaining:
        raise ValueError(f"Missing CLI wheel RECORD entry: {next(iter(remaining))}")


def validate_cli_distributions(staged: Path) -> None:
    sdists = list(staged.glob("desktop_django_starter-*.tar.gz"))
    if len(sdists) != 1 or len(list(staged.iterdir())) != 2:
        raise ValueError("Expected exactly one CLI wheel and one source distribution.")
    sdist = sdists[0]
    stem = sdist.name.removesuffix(".tar.gz")
    wheel = staged / f"{stem}-py3-none-any.whl"
    with zipfile.ZipFile(wheel) as archive:
        for name in ("METADATA", "WHEEL", "RECORD"):
            archive.getinfo(f"{stem}.dist-info/{name}")
        damaged = archive.testzip()
        if damaged is not None:
            raise ValueError(f"Damaged CLI wheel member: {damaged}")
        validate_wheel_record(archive, f"{stem}.dist-info/RECORD")
    with gzip.open(sdist, "rb") as source, tarfile.open(fileobj=source, mode="r:") as archive:
        metadata = archive.getmember(f"{stem}/PKG-INFO")
        if not metadata.isfile() or not metadata.size:
            raise ValueError("Missing CLI source distribution metadata.")
        # getmember scans member headers and skips payloads. A bad late header can
        # look like end-of-archive, so check the terminator at the next header offset.
        source.seek(archive.offset)
        end_marker = bytes(2 * tarfile.BLOCKSIZE)
        if source.read(len(end_marker)) != end_marker:
            raise tarfile.ReadError("Missing CLI source distribution end marker.")
        # Read through gzip EOF to verify the trailer CRC and size.
        while padding := source.read(64 * 1024):
            if padding.strip(b"\0"):
                raise tarfile.ReadError("Unexpected data after CLI source distribution end marker.")


def validate_cli_sources(sdist: Path, cli: Path) -> None:
    """Refuse files missing from the last commit, such as a local .env or database."""
    listing = subprocess.run(
        ["git", "ls-tree", "-r", "-z", "--name-only", "--full-tree", "HEAD"],
        cwd=cli,
        stdout=subprocess.PIPE,
        check=True,
    ).stdout.decode()
    committed = set(listing.split("\0"))
    assets = "src/dds/_assets/"
    unknown = []
    with tarfile.open(sdist) as archive:
        for member in archive:
            name = member.name.partition("/")[2]
            # The build generates PKG-INFO and copies the repository's .gitignore.
            if member.isdir() or name in {"PKG-INFO", ".gitignore"}:
                continue
            # Assets are copies of files elsewhere in the repository.
            asset = name.startswith(assets) and name.removeprefix(assets) in committed
            if not asset and f"cli/{name}" not in committed:
                unknown.append(name)
    if unknown:
        raise ValueError(
            f"Files in the CLI package but not in the last commit: {', '.join(sorted(unknown))}. "
            "Commit or remove them."
        )


def build_cli() -> None:
    cli = Path("cli")
    env = os.environ.copy()
    env.pop("VIRTUAL_ENV", None)
    # Keep the publication stage outside the CLI source archive.
    with staged_directory(cli / "dist", work_parent=cli.parent) as staged:
        subprocess.run(
            ["uv", "build", "--no-create-gitignore", "--out-dir", str(staged.resolve())],
            cwd=cli,
            env=env,
            check=True,
        )
        validate_cli_distributions(staged)
        validate_cli_sources(next(staged.glob("*.tar.gz")), cli)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    download = commands.add_parser("download")
    download.add_argument("shell", choices=PACKAGE_NAMES)
    download.add_argument("run_id")
    latest = commands.add_parser("latest")
    latest.add_argument("shell", choices=PACKAGE_NAMES)
    commands.add_parser("cli-build")
    args = parser.parse_args()
    try:
        if args.command == "download":
            download_package(args.shell, args.run_id)
        elif args.command == "latest":
            print(latest_package_run(args.shell).as_posix())
        else:
            build_cli()
    except subprocess.CalledProcessError as error:
        print(error, file=sys.stderr)
        return error.returncode
    except (
        KeyError,
        csv.Error,
        tarfile.TarError,
        zipfile.BadZipFile,
        EOFError,
        zlib.error,
    ) as error:
        print(f"Invalid CLI distributions: {error}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
