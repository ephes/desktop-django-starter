import hashlib
import importlib.util
import io
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/write-checksums.py"


@pytest.fixture
def checksum_script():
    spec = importlib.util.spec_from_file_location("write_checksums", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_manifest(output, *patterns):
    args = [sys.executable, str(SCRIPT), "--output", str(output)]
    for pattern in patterns:
        args.extend(["--glob", str(pattern)])
    return subprocess.run(args, capture_output=True, text=True, timeout=15)


@pytest.mark.parametrize("alias", ["direct", "symlink", "hardlink"])
def test_refuses_output_identity(tmp_path, alias):
    output = tmp_path / "checksums.txt"
    output.write_text("previous manifest\n")
    source = output
    if alias != "direct":
        source = tmp_path / "alias.txt"
        if alias == "symlink":
            try:
                source.symlink_to(output)
            except OSError:
                pytest.skip("symlink creation unavailable")
        else:
            source.hardlink_to(output)
    result = run_manifest(output, tmp_path / "*" if alias == "direct" else source)
    assert result.returncode != 0
    assert "Manifest output is also an input" in result.stderr
    assert output.read_text() == "previous manifest\n"


def test_refuses_ambiguous_names(tmp_path):
    output = tmp_path / "checksums.txt"
    output.write_text("previous manifest\n")
    for folder in ("a", "b"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "app.zip").write_bytes(folder.encode())
    result = run_manifest(output, tmp_path / "*/*.zip")
    assert result.returncode != 0
    assert "Ambiguous artifact basename" in result.stderr
    assert output.read_text() == "previous manifest\n"


def test_normal_manifest_is_verifiable_and_deterministic(tmp_path):
    output = tmp_path / "checksums.txt"
    for name in ("app.zip", "app.dmg"):
        (tmp_path / name).write_bytes(name.encode())
    result = run_manifest(output, tmp_path / "app.*", tmp_path / "app.zip")
    assert result.returncode == 0, result.stderr
    assert output.read_text().splitlines() == [
        f"{hashlib.sha256(name.encode()).hexdigest()}  {name}" for name in ("app.dmg", "app.zip")
    ]


@pytest.mark.parametrize("default_newline", [None, "\r\n"], ids=["native", "windows"])
def test_manifest_uses_exact_utf8_lf_bytes(tmp_path, monkeypatch, checksum_script, default_newline):
    names = ("app.dmg", "büro.zip")
    for name in names:
        (tmp_path / name).write_bytes(b"artifact")
    output = tmp_path / "checksums.txt"
    expected = "".join(f"{hashlib.sha256(b'artifact').hexdigest()}  {name}\n" for name in names)

    def open_with_platform_newline(path, mode, **kwargs):
        if "x" in mode and "b" not in mode and kwargs.get("newline") is None:
            kwargs["newline"] = default_newline
        return open(path, mode, **kwargs)

    monkeypatch.setattr(checksum_script, "open", open_with_platform_newline, raising=False)
    monkeypatch.setattr(
        sys, "argv", [str(SCRIPT), "--glob", str(tmp_path / "*.*"), "--output", str(output)]
    )

    assert checksum_script.main() == 0
    assert output.read_bytes() == expected.encode("utf-8")


def test_short_stage_write_preserves_manifest(tmp_path, monkeypatch, checksum_script):
    source = tmp_path / "app.zip"
    source.write_bytes(b"artifact")
    output = tmp_path / "checksums.txt"
    output.write_bytes(b"previous manifest\n")

    def open_with_short_stage_write(path, mode, **kwargs):
        handle = open(path, mode, **kwargs)
        if "x" in mode:
            write = handle.write
            handle.write = lambda data: write(data[:-1])
        return handle

    monkeypatch.setattr(checksum_script, "open", open_with_short_stage_write, raising=False)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--glob", str(source), "--output", str(output)])

    with pytest.raises(OSError, match="Short write for checksum staging file"):
        checksum_script.main()
    assert output.read_bytes() == b"previous manifest\n"
    assert not list(tmp_path.glob(".checksums-*"))


def test_stable_artifact_symlink_keeps_its_manifest_name(tmp_path):
    source = tmp_path / "app.zip"
    source.write_bytes(b"artifact")
    alias = tmp_path / "alias.zip"
    try:
        alias.symlink_to(source)
    except OSError:
        pytest.skip("symlink creation unavailable")

    output = tmp_path / "checksums.txt"
    result = run_manifest(output, alias, source)
    assert result.returncode == 0, result.stderr
    assert output.read_text() == f"{hashlib.sha256(b'artifact').hexdigest()}  alias.zip\n"


def test_glob_ignores_symlink_loop_alongside_regular_artifact(tmp_path):
    source = tmp_path / "app.zip"
    source.write_bytes(b"artifact")
    loop = tmp_path / "loop.zip"
    try:
        loop.symlink_to(loop.name)
    except OSError:
        pytest.skip("symlink creation unavailable")

    output = tmp_path / "checksums.txt"
    result = run_manifest(output, tmp_path / "*.zip")
    assert result.returncode == 0, result.stderr
    assert output.read_text() == f"{hashlib.sha256(b'artifact').hexdigest()}  app.zip\n"


@pytest.mark.skipif(os.name == "nt", reason="Windows prevents replacing an open source file")
def test_refuses_artifact_replaced_during_hash(tmp_path, monkeypatch, checksum_script):
    source = tmp_path / "app.zip"
    source.write_bytes(b"artifact")
    replacement = tmp_path / "new.zip"
    replacement.write_bytes(b"new data")
    output = tmp_path / "checksums.txt"
    output.write_bytes(b"previous manifest\n")
    digest = hashlib.sha256()

    class ReplacingDigest:
        def update(self, chunk):
            digest.update(chunk)
            replacement.replace(source)

        hexdigest = digest.hexdigest

    monkeypatch.setattr(checksum_script.hashlib, "sha256", ReplacingDigest)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--glob", str(source), "--output", str(output)])
    with pytest.raises(SystemExit, match="Artifact changed"):
        checksum_script.main()
    assert output.read_bytes() == b"previous manifest\n"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["app.zip", "checksums.txt"]


def test_refuses_earlier_artifact_changed_during_later_hash(tmp_path, monkeypatch, checksum_script):
    first = tmp_path / "a.zip"
    first.write_bytes(b"first")
    second = tmp_path / "b.zip"
    second.write_bytes(b"second")
    output = tmp_path / "checksums.txt"
    output.write_bytes(b"previous manifest\n")
    sha256 = hashlib.sha256

    class UpdatingDigest:
        def __init__(self):
            self.digest = sha256()

        def update(self, chunk):
            self.digest.update(chunk)
            if chunk == b"second":
                first.write_bytes(b"updated first")

        def hexdigest(self):
            return self.digest.hexdigest()

    monkeypatch.setattr(checksum_script.hashlib, "sha256", UpdatingDigest)
    monkeypatch.setattr(
        sys, "argv", [str(SCRIPT), "--glob", str(tmp_path / "*.zip"), "--output", str(output)]
    )
    with pytest.raises(SystemExit, match="Artifact changed"):
        checksum_script.main()
    assert output.read_bytes() == b"previous manifest\n"


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes and filenames")
@pytest.mark.parametrize("name", ["app\n.zip", "app\r.zip", "app\\.zip"])
def test_refuses_unrepresentable_names(tmp_path, name):
    output = tmp_path / "checksums.txt"
    output.write_text("previous")
    source = tmp_path / name
    source.write_bytes(b"artifact")
    result = run_manifest(output, source)
    assert "Unsupported artifact basename" in result.stderr
    assert output.read_text() == "previous"


def test_hash_failure_preserves_manifest(tmp_path):
    output = tmp_path / "checksums.txt"
    output.write_text("previous")
    directory = tmp_path / "directory.zip"
    directory.mkdir()
    assert run_manifest(output, directory).returncode != 0
    assert output.read_text() == "previous"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["checksums.txt", "directory.zip"]


@pytest.mark.parametrize("change", ["modify", "replace"])
def test_refuses_stage_changed_during_final_artifact_validation(
    tmp_path, monkeypatch, checksum_script, change
):
    source = tmp_path / "app.zip"
    source.write_bytes(b"artifact")
    output = tmp_path / "checksums.txt"
    output.write_bytes(b"previous manifest\n")
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"replacement contents")
    verify_artifact = checksum_script.verify_artifact
    expected_stages = {}

    def change_stage(path, expected):
        verify_artifact(path, expected)
        stages = list(tmp_path.glob(".checksums-*"))
        if stages:
            (stage,) = stages
            if change == "replace":
                replacement.replace(stage)
                expected_stages[stage] = b"replacement contents"
            else:
                stage.write_bytes(b"modified contents")

    monkeypatch.setattr(checksum_script, "verify_artifact", change_stage)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--glob", str(source), "--output", str(output)])

    with pytest.raises(SystemExit, match="Checksum staging file changed"):
        checksum_script.main()
    assert output.read_bytes() == b"previous manifest\n"
    assert {stage: stage.read_bytes() for stage in tmp_path.glob(".checksums-*")} == expected_stages


def test_publication_error_survives_stage_cleanup_failure(
    tmp_path, monkeypatch, capsys, checksum_script
):
    source = tmp_path / "app.zip"
    source.write_bytes(b"artifact")
    output = tmp_path / "checksums.txt"
    output.write_bytes(b"previous manifest\n")
    publication_error = PermissionError("replacement refused")
    retained = []

    def fail_replace(source_path, output_path, *, src_dir_fd, dst_dir_fd):
        assert src_dir_fd == dst_dir_fd
        assert tmp_path.resolve() / output_path == output.resolve()
        retained.append(source_path)
        raise publication_error

    def fail_unlink(path, *, dir_fd):
        assert retained == [path]
        raise PermissionError("cleanup refused")

    monkeypatch.setattr(checksum_script.os, "replace", fail_replace)
    monkeypatch.setattr(checksum_script.os, "unlink", fail_unlink)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--glob", str(source), "--output", str(output)])

    with pytest.raises(PermissionError) as raised:
        checksum_script.main()
    assert raised.value is publication_error
    assert output.read_bytes() == b"previous manifest\n"
    assert (tmp_path / retained[0]).is_file()
    assert capsys.readouterr().err == (
        f"Could not remove checksum staging file {retained[0].name!r}.\n"
    )


def test_successful_publication_skips_stage_cleanup(tmp_path, monkeypatch, checksum_script):
    source = tmp_path / "app.zip"
    source.write_bytes(b"artifact")
    output = tmp_path / "checksums.txt"

    def fail_unlink(path, *, dir_fd):
        pytest.fail("published stage should not be unlinked")

    monkeypatch.setattr(checksum_script.os, "unlink", fail_unlink)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--glob", str(source), "--output", str(output)])

    assert checksum_script.main() == 0
    assert output.read_text() == f"{hashlib.sha256(b'artifact').hexdigest()}  app.zip\n"


@pytest.mark.parametrize("existing", [False, True])
def test_refuses_manifest_published_while_staging(tmp_path, monkeypatch, checksum_script, existing):
    source = tmp_path / "old.zip"
    source.write_bytes(b"old")
    newer = tmp_path / "new.zip"
    newer.write_bytes(b"new")
    output = tmp_path / "checksums.txt"
    if existing:
        output.write_bytes(b"previous manifest\n")
    fsync = os.fsync

    def publish_after_stage_sync(fd):
        fsync(fd)
        if stat.S_ISREG(os.fstat(fd).st_mode):
            result = run_manifest(output, newer)
            assert result.returncode == 0, result.stderr

    monkeypatch.setattr(os, "fsync", publish_after_stage_sync)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--glob", str(source), "--output", str(output)])

    with pytest.raises(SystemExit, match="Checksum manifest changed"):
        checksum_script.main()
    assert output.read_text() == f"{hashlib.sha256(b'new').hexdigest()}  new.zip\n"
    assert not list(tmp_path.glob(".checksums-*"))


def test_manifest_cutover_excludes_another_publisher(tmp_path, monkeypatch, checksum_script):
    source = tmp_path / "app.zip"
    source.write_bytes(b"artifact")
    newer = tmp_path / "new.zip"
    newer.write_bytes(b"new")
    output = tmp_path / "checksums.txt"
    replace = os.replace

    def publish_during_replace(src, dst, **kwargs):
        result = run_manifest(output, newer)
        assert result.returncode != 0
        assert "Checksum publication is busy" in result.stderr
        replace(src, dst, **kwargs)

    monkeypatch.setattr(os, "replace", publish_during_replace)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--glob", str(source), "--output", str(output)])

    assert checksum_script.main() == 0
    assert output.read_text() == f"{hashlib.sha256(b'artifact').hexdigest()}  app.zip\n"
    assert not list(tmp_path.glob(".checksums-*"))


@pytest.mark.skipif(os.name != "posix", reason="POSIX directory lock")
def test_unsupported_directory_lock_preserves_manifest(tmp_path, monkeypatch, checksum_script):
    import errno
    import fcntl

    source = tmp_path / "app.zip"
    source.write_bytes(b"artifact")
    output = tmp_path / "checksums.txt"
    output.write_bytes(b"previous manifest\n")

    def unsupported(fd, operation):
        raise OSError(errno.ENOLCK, "No locks available")

    monkeypatch.setattr(fcntl, "flock", unsupported)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--glob", str(source), "--output", str(output)])

    with pytest.raises(SystemExit, match="does not support publication locking"):
        checksum_script.main()
    assert output.read_bytes() == b"previous manifest\n"
    assert not list(tmp_path.glob(".checksums-*"))


@pytest.mark.parametrize(
    "fail_directory",
    [
        False,
        pytest.param(
            True, marks=pytest.mark.skipif(os.name != "posix", reason="POSIX directory fsync")
        ),
    ],
)
def test_sync_failure_reports_publication_state(
    tmp_path, monkeypatch, capsys, checksum_script, fail_directory
):
    source = tmp_path / "app.zip"
    source.write_bytes(b"artifact")
    output = tmp_path / "checksums.txt"
    output.write_text("previous manifest\n")
    expected = f"{hashlib.sha256(b'artifact').hexdigest()}  app.zip\n"

    def sync(descriptor):
        if stat.S_ISDIR(os.fstat(descriptor).st_mode):
            assert output.read_text() == expected
            raise OSError("directory sync refused")
        assert output.read_text() == "previous manifest\n"
        assert os.fstat(descriptor).st_size == len(expected.encode("utf-8"))
        if not fail_directory:
            raise OSError("staged sync refused")

    monkeypatch.setattr(checksum_script.os, "fsync", sync)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--glob", str(source), "--output", str(output)])

    if fail_directory:
        assert checksum_script.main() == 1
        assert "durability is uncertain" in capsys.readouterr().err
        assert output.read_text() == expected
    else:
        with pytest.raises(OSError, match="staged sync refused"):
            checksum_script.main()
        assert output.read_text() == "previous manifest\n"
    assert not capsys.readouterr().out
    assert sorted(path.name for path in tmp_path.iterdir()) == ["app.zip", "checksums.txt"]


@pytest.mark.skipif(os.name != "posix", reason="POSIX directory fsync")
@pytest.mark.parametrize(
    ("sync_fails", "close_fails"),
    [(True, False), (False, True), (True, True)],
    ids=["sync-only", "close-only", "both"],
)
def test_directory_sync_and_close_outcomes(
    tmp_path, monkeypatch, capsys, checksum_script, sync_fails, close_fails
):
    source = tmp_path / "app.zip"
    source.write_bytes(b"artifact")
    output = tmp_path / "checksums.txt"
    output.write_text("previous manifest\n")
    expected = f"{hashlib.sha256(b'artifact').hexdigest()}  app.zip\n"
    fsync = os.fsync
    close = os.close
    directory_fd = None
    directory_closed = False

    def sync(fd):
        nonlocal directory_fd
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            directory_fd = fd
            assert output.read_text() == expected
            if sync_fails:
                raise OSError("directory sync refused")
        fsync(fd)

    def close_directory(fd):
        nonlocal directory_fd, directory_closed
        close(fd)
        if fd == directory_fd:
            directory_fd = None
            directory_closed = True
            if close_fails:
                raise OSError("directory close refused")

    monkeypatch.setattr(os, "fsync", sync)
    monkeypatch.setattr(os, "close", close_directory)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--glob", str(source), "--output", str(output)])

    status = checksum_script.main()
    receipt = capsys.readouterr()
    assert directory_closed
    assert output.read_text() == expected
    assert status == int(sync_fails)
    diagnostics = []
    if sync_fails:
        diagnostics.append(
            f"Replaced {output}, but manifest durability is uncertain: directory sync refused"
        )
        assert not receipt.out
    else:
        assert receipt.out == f"Wrote {output} for 1 artifact(s)\n"
    if close_fails:
        diagnostics.append(
            f"Could not close checksum destination directory for {output}: directory close refused"
        )
    assert receipt.err.splitlines() == diagnostics


@pytest.mark.parametrize(
    "sync_fails",
    [False, pytest.param(True, marks=pytest.mark.skipif(os.name != "posix", reason="POSIX fsync"))],
    ids=["success-receipt", "durability-diagnostic"],
)
def test_closed_stream_preserves_manifest_outcome(
    tmp_path, monkeypatch, capsys, checksum_script, sync_fails
):
    source = tmp_path / "app.zip"
    source.write_bytes(b"artifact")
    output = tmp_path / "checksums.txt"
    expected = f"{hashlib.sha256(b'artifact').hexdigest()}  app.zip\n"
    fsync = os.fsync

    def sync(fd):
        if sync_fails and stat.S_ISDIR(os.fstat(fd).st_mode):
            raise OSError("directory sync refused")
        fsync(fd)

    class ClosedOnFlush(io.StringIO):
        flush_attempted = False

        def flush(self):
            self.flush_attempted = True
            assert output.read_text() == expected
            raise BrokenPipeError("closed reader")

    stream = ClosedOnFlush()
    monkeypatch.setattr(sys, "stderr" if sync_fails else "stdout", stream)
    monkeypatch.setattr(os, "fsync", sync)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--glob", str(source), "--output", str(output)])

    assert checksum_script.main() == (1 if sync_fails else 3)
    assert stream.flush_attempted
    assert output.read_text() == expected
    receipt = capsys.readouterr()
    assert not receipt.out
    if sync_fails:
        assert "manifest durability is uncertain" in stream.getvalue()
    else:
        assert "could not write the success receipt" in receipt.err


def test_broken_stdout_pipe_retains_receipt_exit_status(tmp_path):
    source = tmp_path / "app.zip"
    source.write_bytes(b"artifact")
    output = tmp_path / "checksums.txt"
    reader, writer = os.pipe()
    os.close(reader)
    with os.fdopen(writer, "wb") as stdout:
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--glob", str(source), "--output", str(output)],
            stdout=stdout,
            stderr=subprocess.PIPE,
            timeout=15,
        )

    assert result.returncode == 3, result.stderr
    assert b"could not write the success receipt" in result.stderr
    assert output.read_text() == f"{hashlib.sha256(b'artifact').hexdigest()}  app.zip\n"


@pytest.mark.skipif(os.name != "posix", reason="POSIX directory fsync")
@pytest.mark.parametrize("relative_replace", [True, False])
def test_parent_exchange_after_replace(
    tmp_path, monkeypatch, capsys, checksum_script, relative_replace
):
    source = tmp_path / "app.zip"
    source.write_bytes(b"artifact")
    parent = tmp_path / "destination"
    parent.mkdir()
    moved = tmp_path / "moved"
    output = parent / "checksums.txt"
    output.write_text("previous manifest\n")
    original_parent = parent.stat()
    replace = os.replace
    rename = os.rename
    fsync = os.fsync
    synced = []
    if not relative_replace:
        monkeypatch.setattr(os, "supports_dir_fd", os.supports_dir_fd - {rename})

    def exchange_after_replace(src, dst, **kwargs):
        assert (kwargs.get("dst_dir_fd") is not None) == relative_replace
        replace(src, dst, **kwargs)
        rename(parent, moved)
        parent.mkdir()
        output.write_text("other manifest\n")

    def sync(fd):
        info = os.fstat(fd)
        if stat.S_ISDIR(info.st_mode):
            assert os.path.samestat(info, original_parent)
            synced.append(info.st_ino)
        fsync(fd)

    monkeypatch.setattr(os, "replace", exchange_after_replace)
    monkeypatch.setattr(os, "fsync", sync)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--glob", str(source), "--output", str(output)])

    assert checksum_script.main() == 1
    receipt = capsys.readouterr()
    assert "destination directory changed" in receipt.err
    assert not receipt.out
    assert synced == ([original_parent.st_ino] if relative_replace else [])
    assert output.read_text() == "other manifest\n"
    assert (moved / output.name).read_text() == (
        f"{hashlib.sha256(b'artifact').hexdigest()}  app.zip\n"
    )


@pytest.mark.skipif(os.rename not in os.supports_dir_fd, reason="descriptor-relative replacement")
def test_parent_exchange_before_replace_cleans_original_stage(
    tmp_path, monkeypatch, checksum_script
):
    source = tmp_path / "app.zip"
    source.write_bytes(b"artifact")
    parent = tmp_path / "destination"
    parent.mkdir()
    moved = tmp_path / "moved"
    output = parent / "checksums.txt"
    output.write_text("previous manifest\n")
    fsync = os.fsync

    def exchange_after_stage_sync(fd):
        fsync(fd)
        parent.rename(moved)
        parent.mkdir()
        output.write_text("other manifest\n")

    monkeypatch.setattr(os, "fsync", exchange_after_stage_sync)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--glob", str(source), "--output", str(output)])

    with pytest.raises(SystemExit, match="destination directory changed"):
        checksum_script.main()
    assert output.read_text() == "other manifest\n"
    assert (moved / output.name).read_text() == "previous manifest\n"
    assert list(moved.iterdir()) == [moved / output.name]


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_replacement_preserves_mode_and_symlink(tmp_path):
    target = tmp_path / "target.txt"
    target.write_text("previous")
    target.chmod(0o640)
    output = tmp_path / "checksums.txt"
    output.symlink_to(target)
    source = tmp_path / "app.zip"
    source.write_bytes(b"artifact")
    assert run_manifest(output, source).returncode == 0
    assert output.is_symlink()
    assert stat.S_IMODE(target.stat().st_mode) == 0o640
    assert "app.zip" in target.read_text()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["app.zip", "checksums.txt", "target.txt"]


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_new_manifest_obeys_umask(tmp_path):
    source = tmp_path / "app.zip"
    source.write_bytes(b"artifact")
    output = tmp_path / "checksums.txt"
    old_mask = os.umask(0o027)
    try:
        assert run_manifest(output, source).returncode == 0
    finally:
        os.umask(old_mask)
    assert stat.S_IMODE(output.stat().st_mode) == 0o640


@pytest.mark.parametrize("unsuitable", ["missing", "directory"])
def test_each_pattern_requires_a_regular_artifact(tmp_path, unsuitable):
    source = tmp_path / "app.zip"
    source.write_bytes(b"installer")
    output = tmp_path / "checksums.txt"
    output.write_text("previous manifest\n")
    metadata = tmp_path / "latest.yml"
    if unsuitable == "directory":
        metadata.mkdir()
    result = run_manifest(output, tmp_path / "*.zip", metadata)
    assert result.returncode != 0
    assert "No artifacts matched" in result.stderr
    assert str(metadata) in result.stderr
    assert output.read_text() == "previous manifest\n"


def test_all_unmatched_patterns_are_reported(tmp_path):
    output = tmp_path / "checksums.txt"
    (tmp_path / "app.zip").write_bytes(b"installer")
    missing = [tmp_path / "*.yml", tmp_path / "*.blockmap"]
    result = run_manifest(output, tmp_path / "*.zip", *missing)
    assert result.returncode != 0
    assert all(str(pattern) in result.stderr for pattern in missing)
    assert not output.exists()


def test_optional_patterns_share_deduplication_and_allow_absence(tmp_path):
    source = tmp_path / "app.zip"
    source.write_bytes(b"installer")
    output = tmp_path / "checksums.txt"
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--output",
            str(output),
            "--glob",
            str(source),
            "--optional-glob",
            str(tmp_path / "*.sig"),
            "--optional-glob",
            str(source),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert len(output.read_text().splitlines()) == 1


@pytest.mark.parametrize("optional_exists", [False, True])
def test_optional_patterns_cannot_bypass_required_inputs_or_output_safety(
    tmp_path, optional_exists
):
    source = tmp_path / "app.zip"
    source.write_bytes(b"installer")
    output = tmp_path / "checksums.txt"
    output.write_text("previous")
    required = source if optional_exists else tmp_path / "missing.yml"
    optional = output if optional_exists else source
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--output",
            str(output),
            "--glob",
            str(required),
            "--optional-glob",
            str(optional),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert ("Manifest output is also an input" if optional_exists else "No artifacts matched") in (
        result.stderr
    )
    assert output.read_text() == "previous"
