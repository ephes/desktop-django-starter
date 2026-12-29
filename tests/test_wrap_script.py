"""Run scripts/wrap against synthetic projects with stand-ins for the agents."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WRAP = ROOT / "scripts" / "wrap"

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="scripts/wrap needs a POSIX shell")


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    project = tmp_path / "project"
    project.mkdir()
    (project / "manage.py").touch()
    identity = ("-c", "user.name=Test", "-c", "user.email=test@example.invalid")
    for args in (
        ("init", "-q"),
        ("add", "-A"),
        (*identity, "commit", "-q", "--no-verify", "-m", "Synthetic project"),
    ):
        subprocess.run(["git", *args], cwd=project, check=True, timeout=60)

    tools = tmp_path / "bin"
    tools.mkdir()
    for name in ("node", "npm", "just", "claude", "codex", "pi"):
        tool = tools / name
        tool.write_text('#!/bin/sh\nprintf "%s\\n" "$(basename "$0")" "$@" > "$AGENT_LOG"\n')
        tool.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tools}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("AGENT_LOG", str(tmp_path / "agent.log"))
    return project


def wrap(project: Path, *args: str, terminal: bool = False) -> subprocess.CompletedProcess[str]:
    command = ["bash", str(WRAP), *args]
    if not terminal:
        return subprocess.run(
            command,
            cwd=project,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=60,
        )
    controller, device = os.openpty()
    try:
        return subprocess.run(
            command,
            cwd=project,
            stdin=device,
            stdout=device,
            stderr=subprocess.PIPE,
            text=True,
            timeout=60,
        )
    finally:
        os.close(device)
        os.close(controller)


@pytest.mark.parametrize("force", [(), ("--force",)])
def test_failed_git_status_is_not_a_clean_worktree(
    project: Path, monkeypatch: pytest.MonkeyPatch, force: tuple[str, ...]
) -> None:
    broken_index = project.parent / "broken-index"
    broken_index.write_text("not an index")
    monkeypatch.setenv("GIT_INDEX_FILE", str(broken_index))

    result = wrap(project, *force)

    assert result.returncode == 1
    assert "git status failed" in result.stderr
    assert "Working tree clean" not in result.stdout


def test_force_permits_known_changes(project: Path) -> None:
    assert wrap(project).returncode == 0
    (project / "manage.py").write_text("changed")
    assert wrap(project).returncode == 1
    assert wrap(project, "--force").returncode == 0


@pytest.mark.parametrize("agent", ["claude", "codex"])
def test_agents_keep_their_approvals_unless_asked_otherwise(project: Path, agent: str) -> None:
    log = project.parent / "agent.log"
    run = ("--run", "--agent", agent)

    result = wrap(project, *run)
    assert result.returncode == 1
    assert f"{agent} needs a terminal to ask for approval" in result.stderr
    assert not log.exists()

    result = wrap(project, *run, terminal=True)
    assert result.returncode == 0, result.stderr
    arguments = log.read_text().splitlines()
    assert arguments[:2] == [agent, "# Wrap this Django project in an Electron shell"]
    assert not any(line.startswith("--dangerously") for line in arguments)

    result = wrap(project, *run, "--skip-approvals")
    assert result.returncode == 0, result.stderr
    assert any(line.startswith("--dangerously") for line in log.read_text().splitlines())
