#!/usr/bin/env python3
from __future__ import annotations

import argparse
import glob
import hashlib
import os
import stat
import sys
from contextlib import suppress
from pathlib import Path
from uuid import uuid4


def artifact_generation(info: os.stat_result) -> tuple[int, ...]:
    # Windows pathname stat and descriptor stat can report different ctimes.
    timestamp = info.st_birthtime_ns if os.name == "nt" else info.st_ctime_ns
    return (
        stat.S_IFMT(info.st_mode),
        info.st_dev,
        info.st_ino,
        info.st_size,
        info.st_mtime_ns,
        timestamp,
    )


def verify_artifact(path: Path, expected: os.stat_result) -> None:
    try:
        current = path.stat()
    except (FileNotFoundError, NotADirectoryError) as error:
        raise SystemExit(f"Artifact changed: {path}") from error
    if artifact_generation(current) != artifact_generation(expected):
        raise SystemExit(f"Artifact changed: {path}")


def open_artifact(path: str, flags: int) -> int:
    return os.open(path, flags | getattr(os, "O_NONBLOCK", 0))


def sha256_digest(path: Path, expected: os.stat_result) -> str:
    digest = hashlib.sha256()
    with open(path, "rb", buffering=0, opener=open_artifact) as handle:
        before = os.fstat(handle.fileno())
        if artifact_generation(before) != artifact_generation(expected):
            raise SystemExit(f"Artifact changed: {path}")
        remaining = before.st_size
        while remaining:
            chunk = handle.read(min(remaining, 1024 * 1024))
            if not chunk:
                raise SystemExit(f"Artifact changed: {path}")
            digest.update(chunk)
            remaining -= len(chunk)
        after = os.fstat(handle.fileno())
        if (
            artifact_generation(after) != artifact_generation(before)
            or after.st_ctime_ns != before.st_ctime_ns
        ):
            raise SystemExit(f"Artifact changed: {path}")
        verify_artifact(path, expected)
    return digest.hexdigest()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Write a SHA-256 manifest for one platform artifact set."
    )
    parser.add_argument(
        "--glob",
        action="append",
        dest="patterns",
        required=True,
        help="Required artifact glob; must match at least one regular file.",
    )
    parser.add_argument(
        "--optional-glob",
        action="append",
        dest="optional_patterns",
        default=[],
        help="Include matching regular files when present, for example optional signatures.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Path to the checksum manifest to write.",
    )
    return parser.parse_args()


def resolve_matches(
    patterns: list[str], optional_patterns: list[str]
) -> list[tuple[Path, os.stat_result]]:
    matches: list[tuple[Path, os.stat_result]] = []
    seen: set[Path] = set()
    missing_patterns: list[str] = []
    for pattern in [*patterns, *optional_patterns]:
        found = False
        for match in sorted(map(Path, glob.glob(pattern))):
            if not match.is_file():
                continue
            info = match.stat()
            if not stat.S_ISREG(info.st_mode):
                raise SystemExit(f"Artifact changed: {match}")
            found = True
            resolved = match.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            matches.append((match, info))
        if not found and pattern in patterns:
            missing_patterns.append(pattern)
    if missing_patterns:
        raise SystemExit(f"No artifacts matched required pattern(s): {', '.join(missing_patterns)}")
    return matches


def same_directory(path: Path, expected: os.stat_result) -> bool:
    try:
        return os.path.samestat(path.stat(), expected)
    except (FileNotFoundError, NotADirectoryError):
        return False


def replace_manifest(
    output: Path,
    contents: bytes,
    matches: list[tuple[Path, os.stat_result]],
    directory: int | None,
    parent: os.stat_result,
) -> None:
    destination = Path(output.name) if directory is not None else output
    stage = destination.with_name(f".checksums-{uuid4().hex}")
    owned_stage = None

    def open_stage(path: str, flags: int) -> int:
        return os.open(path, flags, 0o600, dir_fd=directory)

    if directory is None and not same_directory(output.parent, parent):
        raise SystemExit(f"Checksum destination directory changed: {output.parent}")

    try:
        mode = stat.S_IMODE(os.stat(destination, dir_fd=directory).st_mode)
    except FileNotFoundError:
        creation_mask = os.umask(0)
        os.umask(creation_mask)
        mode = 0o666 & ~creation_mask

    try:
        with open(stage, "xb", opener=open_stage) as handle:
            owned_stage = os.fstat(handle.fileno())
            if handle.write(contents) != len(contents):
                raise OSError(f"Short write for checksum staging file: {stage.name}")
            handle.flush()
            if os.name == "posix":
                os.fchmod(handle.fileno(), mode)
            else:
                if not same_directory(output.parent, parent):
                    raise SystemExit(f"Checksum destination directory changed: {output.parent}")
                stage.chmod(mode)
            os.fsync(handle.fileno())
            synced_stage = artifact_generation(os.fstat(handle.fileno()))
        for path, info in matches:
            verify_artifact(path, info)
        if not same_directory(output.parent, parent):
            raise SystemExit(f"Checksum destination directory changed: {output.parent}")
        try:
            current_stage = os.stat(stage, dir_fd=directory, follow_symlinks=False)
        except (FileNotFoundError, NotADirectoryError) as error:
            raise SystemExit(f"Checksum staging file changed: {stage.name}") from error
        if artifact_generation(current_stage) != synced_stage:
            raise SystemExit(f"Checksum staging file changed: {stage.name}")
        os.replace(stage, destination, src_dir_fd=directory, dst_dir_fd=directory)
    except BaseException:
        if owned_stage is not None:
            try:
                if directory is None and not same_directory(output.parent, parent):
                    raise OSError("Checksum destination directory changed")
                with suppress(FileNotFoundError):
                    current_stage = os.stat(stage, dir_fd=directory, follow_symlinks=False)
                    if os.path.samestat(current_stage, owned_stage):
                        os.unlink(stage, dir_fd=directory)
            except OSError:
                with suppress(OSError, ValueError):
                    print(
                        f"Could not remove checksum staging file {stage.name!r}.",
                        file=sys.stderr,
                    )
        raise


def main() -> int:
    args = parse_args()
    matches = resolve_matches(args.patterns, args.optional_patterns)
    if not matches:
        raise SystemExit(f"No artifacts matched: {', '.join(args.patterns)}")

    names: set[str] = set()
    for path, _ in matches:
        if path.resolve() == args.output.resolve() or (
            args.output.exists() and path.samefile(args.output)
        ):
            raise SystemExit(f"Manifest output is also an input: {path}")
        if path.name in names:
            raise SystemExit(f"Ambiguous artifact basename: {path.name}")
        if "\n" in path.name or "\r" in path.name or "\\" in path.name:
            raise SystemExit(f"Unsupported artifact basename: {path.name!r}")
        names.add(path.name)

    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"{sha256_digest(path, info)}  {path.name}" for path, info in matches]
    directory = os.open(output.parent, os.O_RDONLY | os.O_DIRECTORY) if os.name == "posix" else None
    # os.replace shares os.rename's dir_fd support.
    relative_to = directory if os.rename in os.supports_dir_fd else None
    try:
        parent = os.fstat(directory) if directory is not None else output.parent.stat()
        contents = ("\n".join(lines) + "\n").encode("utf-8")
        replace_manifest(output, contents, matches, relative_to, parent)
        # A path-based replacement needs an identity check before any directory sync.
        moved = relative_to is None and not same_directory(output.parent, parent)
        if directory is not None and not moved:
            try:
                os.fsync(directory)
            except OSError as error:
                print(
                    f"Replaced {args.output}, but manifest durability is uncertain: {error}",
                    file=sys.stderr,
                )
                return 1
    finally:
        if directory is not None:
            try:
                os.close(directory)
            except OSError as error:
                with suppress(OSError, ValueError):
                    print(
                        f"Could not close checksum destination directory for {args.output}: "
                        f"{error}",
                        file=sys.stderr,
                    )
    if moved or not same_directory(output.parent, parent):
        print(
            f"Replaced manifest, but destination directory changed: {args.output}", file=sys.stderr
        )
        return 1
    print(f"Wrote {args.output} for {len(matches)} artifact(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
