"""User-level config helpers for wrapper defaults."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# The standalone CLI supports Python 3.10, below the root project floor.
if sys.version_info >= (3, 11):  # noqa: UP036
    import tomllib
else:
    import tomli as tomllib

SUPPORTED_HARNESSES = ("claude", "pi", "codex")
OPENAI_MODEL_EXAMPLE = "gpt-6.2-sol"
DEFAULT_PI_MODEL = f"openai-codex/{OPENAI_MODEL_EXAMPLE}"
_OPENAI_PROVIDERS = frozenset({"openai", "openai-codex"})
_APPROVED_OPENAI_MODELS = frozenset({OPENAI_MODEL_EXAMPLE, "gpt-6.2-astra"})
_BARE_OPENAI_MODEL = re.compile(r"^(?:gpt-(?!oss(?:-|$))|chatgpt-|codex-|o[1-9](?:-|$))")
_PI_THINKING_LEVELS = frozenset({"off", "minimal", "low", "medium", "high", "xhigh", "max"})
_WRAP_SECTION = "wrap"
# Windows refuses to replace a file while another process or thread is replacing
# or reading it, and refuses to open one that is being replaced, so a concurrent
# save or load sees a short-lived PermissionError there. Elsewhere a
# PermissionError is a real permission problem and is not retried.
_SHARING_RETRY_DELAYS: tuple[float, ...] = (0.01, 0.02, 0.05, 0.1, 0.2) if os.name == "nt" else ()


class ConfigError(RuntimeError):
    """Raised when the user config cannot be read, parsed, or saved."""


@dataclass(frozen=True)
class WrapperConfig:
    """Persisted wrapper defaults."""

    harness: str
    model: str | None = None


def is_unapproved_openai_model(harness: str, model: str | None) -> bool:
    """Return whether DDS refuses the model before launching the harness."""
    if not model or harness not in ("codex", "pi"):
        return False

    reference = model.strip()
    if harness == "pi":
        base, _, suffix = reference.rpartition(":")
        if suffix in _PI_THINKING_LEVELS:
            reference = base

    provider, separator, model_id = reference.lower().partition("/")
    if separator:
        if provider.strip() not in _OPENAI_PROVIDERS:
            return False
        model_id = model_id.strip()
    else:
        model_id = provider
        if not _BARE_OPENAI_MODEL.match(model_id):
            return False

    return model_id not in _APPROVED_OPENAI_MODELS


def approved_model_replacement(harness: str) -> str:
    """Return an approved model reference for the selected harness."""
    return DEFAULT_PI_MODEL if harness == "pi" else OPENAI_MODEL_EXAMPLE


def default_config_path() -> Path:
    """Return the user config location for wrapper defaults."""
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", ""))
        if not base.is_absolute():
            base = Path.home() / ".config"
    return base / "dds" / "config.toml"


def detect_installed_harnesses(
    which: Callable[[str], str | None] = shutil.which,
) -> dict[str, str]:
    """Return supported harnesses found on PATH, in display order."""
    found: dict[str, str] = {}
    for harness in SUPPORTED_HARNESSES:
        resolved = which(harness)
        if resolved:
            found[harness] = resolved
    return found


def load_wrapper_config(path: Path | None = None) -> WrapperConfig | None:
    """Load wrapper defaults from disk, if present."""
    resolved_path = path or default_config_path()
    try:
        content: str = _retry_sharing_violation(lambda: resolved_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, UnicodeError) as exc:
        raise ConfigError(f"Could not read {resolved_path}: {exc}") from exc

    return _parse_wrapper_config(content, resolved_path)


def _retry_sharing_violation(operation: Callable[[], Any]) -> Any:
    """Run a file operation, waiting out transient sharing violations."""
    for delay in _SHARING_RETRY_DELAYS:
        try:
            return operation()
        except PermissionError:
            time.sleep(delay)
    return operation()


def save_wrapper_config(config: WrapperConfig, path: Path | None = None) -> Path:
    """Persist wrapper defaults to disk."""
    if config.harness not in SUPPORTED_HARNESSES:
        supported = ", ".join(SUPPORTED_HARNESSES)
        raise ConfigError(f"Unsupported harness {config.harness!r}. Expected one of: {supported}.")

    resolved_path = path or default_config_path()

    lines = [
        f"[{_WRAP_SECTION}]",
        f"harness = {json.dumps(config.harness, ensure_ascii=False)}",
    ]
    if config.model:
        lines.append(f"model = {json.dumps(config.model, ensure_ascii=False)}")
    content = ("\n".join(lines) + "\n").replace("\x7f", "\\u007f")

    try:
        payload = content.encode("utf-8")
        _parse_wrapper_config(content, resolved_path)
    except (UnicodeEncodeError, ConfigError) as exc:
        raise ConfigError(f"{resolved_path}: model value cannot be saved as UTF-8 TOML.") from exc

    resolved_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=resolved_path.parent,
            prefix=f"{resolved_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temp_path = Path(stream.name)
            stream.write(payload)
        _retry_sharing_violation(lambda: temp_path.replace(resolved_path))
    except BaseException as exc:
        cleanup_failure = None
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError as cleanup_error:
                cleanup_failure = cleanup_error
        if not isinstance(exc, OSError):
            raise
        message = f"Could not write {resolved_path}: {exc}"
        if cleanup_failure is not None:
            message += f"\nCould not remove temporary config {temp_path}: {cleanup_failure}"
        raise ConfigError(message) from exc

    return resolved_path


def _parse_wrapper_config(content: str, source: Path) -> WrapperConfig:
    try:
        document = tomllib.loads(content)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{source}: invalid TOML: {exc}") from exc

    if _WRAP_SECTION not in document:
        raise ConfigError(f"{source}: missing [{_WRAP_SECTION}] section")
    wrap_values = document[_WRAP_SECTION]
    if not isinstance(wrap_values, dict):
        raise ConfigError(f"{source}: expected wrap to be a table")

    harness = wrap_values.get("harness")
    if not isinstance(harness, str) or harness not in SUPPORTED_HARNESSES:
        supported = ", ".join(SUPPORTED_HARNESSES)
        raise ConfigError(f"{source}: expected wrap.harness to be one of: {supported}")

    model = wrap_values.get("model")
    if "model" in wrap_values and not isinstance(model, str):
        raise ConfigError(f"{source}: expected wrap.model to be a string")
    return WrapperConfig(harness=harness, model=model or None)
