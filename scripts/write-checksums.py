#!/usr/bin/env python3
from __future__ import annotations

import argparse
import glob
import hashlib
import os
import stat
import sys
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import TextIO
from uuid import uuid4

RECEIPT_FAILED = 3


def write_message(message: str, stream: TextIO | None) -> bool:
    if stream is None:
        return False
    try:
        print(message, file=stream, flush=True)
    except (OSError, ValueError):
        if stream is sys.__stdout__ or stream is sys.__stderr__:
            # A second failed flush at interpreter shutdown can override the
            # publication exit status. Send any buffered bytes to the sink.
            with suppress(OSError, ValueError):
                fd = stream.fileno()
                sink = os.open(os.devnull, os.O_WRONLY)
                if sink != fd:
                    try:
                        os.dup2(sink, fd)
                    finally:
                        os.close(sink)
        return False
    return True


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


def manifest_stat(path: Path, directory: int | None) -> os.stat_result | None:
    try:
        return os.stat(path, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return None


@contextmanager
def publication_lock(output: Path, directory: int | None) -> Iterator[None]:
    busy = f"Checksum publication is busy in {output.parent}; retry after it finishes"
    if directory is not None:
        import fcntl

        try:
            fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise SystemExit(busy) from error
        except OSError as error:
            # NFS, CIFS and some FUSE mounts reject directory locks.
            raise SystemExit(
                f"Checksum destination does not support publication locking: "
                f"{output.parent}: {error}"
            ) from error
        # The caller closes the locked directory after syncing it.
        yield
        return

    import msvcrt

    lock_path = output.with_name(".checksum-publication.lock")
    if output == lock_path:
        raise SystemExit(f"Checksum output is reserved for publication locking: {output}")
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        # Windows allows byte-range locks past EOF. Keep this lock file in place
        # so every participating publisher locks the same file.
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except PermissionError as error:
            raise SystemExit(busy) from error
        try:
            yield
        finally:
            with suppress(OSError):
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    finally:
        with suppress(OSError):
            os.close(fd)


def replace_manifest(
    output: Path,
    contents: bytes,
    matches: list[tuple[Path, os.stat_result]],
    destination_directory: int | None,
    parent: os.stat_result,
) -> None:
    # os.replace shares os.rename's dir_fd support.
    directory = destination_directory if os.rename in os.supports_dir_fd else None
    destination = Path(output.name) if directory is not None else output
    stage = destination.with_name(f".checksums-{uuid4().hex}")
    owned_stage = None

    def open_stage(path: str, flags: int) -> int:
        return os.open(path, flags, 0o600, dir_fd=directory)

    if directory is None and not same_directory(output.parent, parent):
        raise SystemExit(f"Checksum destination directory changed: {output.parent}")

    original = manifest_stat(destination, directory)
    original_generation = artifact_generation(original) if original is not None else None
    if original is None:
        creation_mask = os.umask(0)
        os.umask(creation_mask)
        mode = 0o666 & ~creation_mask
    else:
        mode = stat.S_IMODE(original.st_mode)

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
        with publication_lock(output, destination_directory):
            if not same_directory(output.parent, parent):
                raise SystemExit(f"Checksum destination directory changed: {output.parent}")
            current = manifest_stat(destination, directory)
            current_generation = artifact_generation(current) if current is not None else None
            if current_generation != original_generation:
                raise SystemExit(f"Checksum manifest changed: {output}")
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
    relative_replace = directory is not None and os.rename in os.supports_dir_fd
    try:
        parent = os.fstat(directory) if directory is not None else output.parent.stat()
        contents = ("\n".join(lines) + "\n").encode("utf-8")
        replace_manifest(output, contents, matches, directory, parent)
        # A path-based replacement needs an identity check before any directory sync.
        moved = not relative_replace and not same_directory(output.parent, parent)
        if directory is not None and not moved:
            try:
                os.fsync(directory)
            except OSError as error:
                write_message(
                    f"Replaced {args.output}, but manifest durability is uncertain: {error}",
                    sys.stderr,
                )
                return 1
    finally:
        if directory is not None:
            try:
                os.close(directory)
            except OSError as error:
                write_message(
                    f"Could not close checksum destination directory for {args.output}: {error}",
                    sys.stderr,
                )
    if moved or not same_directory(output.parent, parent):
        write_message(
            f"Replaced manifest, but destination directory changed: {args.output}", sys.stderr
        )
        return 1
    if write_message(f"Wrote {args.output} for {len(matches)} artifact(s)", sys.stdout):
        return 0
    write_message(
        f"Installed checksum manifest at {args.output}, but could not write the success receipt.",
        sys.stderr,
    )
    return RECEIPT_FAILED


if __name__ == "__main__":
    raise SystemExit(main())
