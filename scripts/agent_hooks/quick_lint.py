#!/usr/bin/env python3
"""Best-effort targeted post-edit lint hook. Python 3.13+, stdlib only."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any


def emit_empty_result() -> None:
    # Antigravity PostToolUse requires an empty JSON object on stdout.
    print("{}")


def workspace_root(payload: dict[str, Any]) -> Path:
    paths = payload.get("workspacePaths")
    if isinstance(paths, list) and paths and isinstance(paths[0], str):
        candidate = Path(paths[0]).expanduser()
        if candidate.exists():
            return candidate
    cwd = payload.get("cwd")
    if isinstance(cwd, str) and cwd:
        return Path(cwd).expanduser()
    return Path.cwd()


def resolve_edited_path(payload: dict[str, Any]) -> tuple[Path | None, Path]:
    root = workspace_root(payload)
    tool_call = payload.get("toolCall")
    if not isinstance(tool_call, dict):
        return None, root
    args = tool_call.get("args")
    if not isinstance(args, dict):
        return None, root
    raw_path = args.get("Path", args.get("path"))
    if not isinstance(raw_path, str) or not raw_path.strip():
        return None, root

    candidate = Path(raw_path.strip().strip("\"'"))
    if not candidate.is_absolute():
        candidate = root / candidate
    try:
        candidate = candidate.resolve()
    except OSError:
        return None, root
    return candidate, root


def run_and_report(command: list[str], cwd: Path, label: str, shell: bool = False) -> None:
    try:
        completed = subprocess.run(
            command if not shell else " ".join(command),
            cwd=str(cwd),
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=45,
            check=False,
            shell=shell,
        )
    except FileNotFoundError:
        print(f"InfraPulse quick lint: {label} unavailable; skipped.", file=sys.stderr)
        return
    except subprocess.TimeoutExpired:
        print(f"InfraPulse quick lint: {label} timed out; review manually.", file=sys.stderr)
        return
    except OSError as exc:
        print(f"InfraPulse quick lint: {label} could not run ({exc}); review manually.", file=sys.stderr)
        return

    output = completed.stdout.strip()
    if output:
        print(output[-6000:], file=sys.stderr)
    if completed.returncode == 0:
        print(f"InfraPulse quick lint: {label} passed.", file=sys.stderr)
    else:
        print(
            f"InfraPulse quick lint: {label} returned {completed.returncode}; "
            "the edit is not automatically reverted. Review and fix before merge.",
            file=sys.stderr,
        )


def main() -> int:
    try:
        payload = json.loads(sys.stdin.read() or "{}")
        if not isinstance(payload, dict):
            payload = {}
    except (json.JSONDecodeError, ValueError):
        payload = {}

    tool_call = payload.get("toolCall")
    if not isinstance(tool_call, dict) or tool_call.get("name") not in {"write_file", "edit_file"}:
        emit_empty_result()
        return 0

    edited_path, root = resolve_edited_path(payload)
    if edited_path is None or not edited_path.exists() or not edited_path.is_file():
        print("InfraPulse quick lint: edited path unavailable; skipped.", file=sys.stderr)
        emit_empty_result()
        return 0

    suffix = edited_path.suffix.lower()

    if suffix == ".py":
        ruff = shutil.which("ruff")
        if ruff:
            run_and_report([ruff, "check", str(edited_path)], root, "Ruff")
        elif importlib.util.find_spec("ruff") is not None:
            run_and_report([sys.executable, "-m", "ruff", "check", str(edited_path)], root, "Ruff")
        else:
            print("InfraPulse quick lint: Ruff is not installed; skipped during bootstrap.", file=sys.stderr)

    elif suffix in {".ts", ".tsx"}:
        frontend_dir = root / "frontend"
        if "frontend" in edited_path.parts:
            try:
                index = edited_path.parts.index("frontend")
                frontend_dir = Path(*edited_path.parts[:index + 1])
                if not frontend_dir.is_absolute():
                    frontend_dir = root / frontend_dir
            except ValueError:
                pass

        local_eslint = frontend_dir / "node_modules" / ".bin" / ("eslint.cmd" if os.name == "nt" else "eslint")
        global_eslint = shutil.which("eslint")
        relative_file = os.path.relpath(edited_path, frontend_dir)

        if local_eslint.is_file():
            if os.name == "nt":
                command = [f'"{local_eslint}" "{relative_file}"']
                run_and_report(command, frontend_dir, "ESLint", shell=True)
            else:
                run_and_report([str(local_eslint), relative_file], frontend_dir, "ESLint")
        elif global_eslint:
            run_and_report([global_eslint, relative_file], frontend_dir, "ESLint")
        else:
            print("InfraPulse quick lint: local/global ESLint is not installed; skipped during bootstrap.", file=sys.stderr)

    else:
        print(f"InfraPulse quick lint: no targeted check configured for {suffix or 'extensionless file'}; skipped.", file=sys.stderr)

    # PostToolUse must not fail the just-completed edit or corrupt the hook protocol.
    emit_empty_result()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
