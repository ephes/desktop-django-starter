"""Entry point for the dds CLI."""

from __future__ import annotations

import argparse
import sys

from dds import __version__
from dds.config import DEFAULT_PI_MODEL


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="dds",
        description="Wrap any Django project in an Electron shell.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command")

    # --- init ---
    subparsers.add_parser(
        "init",
        help="Configure default harness and model for dds wrap --run",
    )

    # --- wrap ---
    wrap_parser = subparsers.add_parser(
        "wrap", help="Wrap the Django project in the current directory"
    )
    wrap_parser.add_argument(
        "--run",
        action="store_true",
        help="Invoke the agent after preflight passes (default: preflight only)",
    )
    wrap_parser.add_argument(
        "--agent",
        "--harness",
        dest="agent",
        default=None,
        choices=["claude", "pi", "codex"],
        help="Agent harness to use. Overrides saved config or auto-detect.",
    )
    wrap_parser.add_argument(
        "--model",
        help=(
            "Model to pass to the selected agent. "
            "Overrides any saved default model. "
            "When omitted, a saved model is used only for its matching harness; "
            "otherwise the harness CLI default is used; "
            f"pi defaults to {DEFAULT_PI_MODEL}. "
            "Configured OpenAI models for Codex and Pi must be on the approved GPT-6.2 list."
        ),
    )
    wrap_parser.add_argument(
        "--skip-approvals",
        action="store_true",
        help=(
            "With --run, let Claude or Codex work unattended without asking for "
            "approval, and Codex without its sandbox. Use it only in an isolated "
            "environment. Pi has no approval prompts."
        ),
    )
    wrap_parser.add_argument(
        "--force",
        action="store_true",
        help=(
            "Permit known dirty worktrees and existing electron/ directories. "
            "A failed Git inspection still blocks wrapping, as does a file or "
            "dangling symlink at electron."
        ),
    )
    wrap_parser.add_argument(
        "--emit-prompt",
        action="store_true",
        help="Print the resolved wrapping prompt to stdout and exit",
    )

    # --- doctor ---
    subparsers.add_parser("doctor", help="Check prerequisites for wrapping")

    args = parser.parse_args(argv)

    if args.command is None:
        parser.print_help()
        sys.exit(0)

    if args.command == "wrap":
        from dds.wrap import run_wrap

        run_wrap(
            run_agent=args.run,
            agent=args.agent,
            model=args.model,
            force=args.force,
            emit_prompt=args.emit_prompt,
            skip_approvals=args.skip_approvals,
        )
    elif args.command == "init":
        from dds.wrap import run_init

        run_init()
    elif args.command == "doctor":
        from dds.doctor import run_doctor

        run_doctor()
