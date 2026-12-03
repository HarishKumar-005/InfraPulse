#!/usr/bin/env python3
"""Antigravity PreToolUse guard for InfraPulse. Python 3.13+, stdlib only."""
from __future__ import annotations

import json
import re
import sys
from typing import Any


def emit(decision: str, reason: str) -> None:
    """Write the Antigravity hook protocol response to stdout."""
    print(json.dumps({"decision": decision, "reason": reason}))


def normalise(value: str) -> str:
    value = value.strip().strip("\"'`")
    value = value.replace("\\", "/")
    value = re.sub(r"/+", "/", value)
    return value.lower()


def is_env_example(path: str) -> bool:
    return path.rsplit("/", 1)[-1] in {".env.example", ".env.sample", ".env.template"}


def sensitive_path_reason(value: str) -> str | None:
    path = normalise(value)
    if not path:
        return None

    basename = path.rsplit("/", 1)[-1]
    if basename.startswith(".env") and not is_env_example(path):
        return "access to an environment/secret file is blocked; use safe .env.example documentation instead"

    parts = [part for part in path.split("/") if part]
    sensitive_dirs = {
        "secrets", "secret", "credentials", ".ssh",
        "private-keys", "private_keys", "private-keys-store",
        "seaweedfs", "infrapulse-evidence",
        "private-evidence", "private_evidence",
        "evidence-uploads", "evidence_uploads",
        "private-uploads", "private_uploads",
    }
    if any(part in sensitive_dirs for part in parts):
        return "access to secrets or private uploaded-evidence storage paths is blocked"

    if len(parts) >= 2 and (
        ("uploads" in parts and "evidence" in parts)
        or ("evidence" in parts and "uploads" in parts)
    ):
        return "access to private evidence upload paths is blocked"

    if basename in {"id_rsa", "id_ed25519", "credentials.json"}:
        return "access to private key or credential files is blocked"

    if re.match(r"^(service-account|firebase-adminsdk).+\.json$", basename):
        return "access to service-account credential files is blocked"

    if re.search(r"\.(pem|p12|pfx|key|keystore)$", basename):
        return "access to private key/certificate files is blocked"

    # Block image binaries stored under an evidence directory, but do not block
    # source files such as backend/app/evidence/evidence_service.py.
    image_extensions = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
    if "evidence" in parts and any(basename.endswith(ext) for ext in image_extensions):
        return "direct access to private uploaded evidence images is blocked"

    return None


DESTRUCTIVE_PATTERNS = [
    (re.compile(r"\brm\s+-(?:[a-z]*r[a-z]*f[a-z]*|[a-z]*f[a-z]*r[a-z]*)\b", re.I),
     "destructive rm recursive/force command is blocked"),
    (re.compile(r"\brm\s+--recursive\b.*\b--force\b", re.I),
     "destructive rm --recursive --force command is blocked"),
    (re.compile(r"\bdrop\s+(?:database|table)\b", re.I),
     "DROP DATABASE/TABLE is blocked"),
    (re.compile(r"\bgit\s+push\b(?:(?![;&|]).)*(?:--force(?:-with-lease)?|(?:^|\s)-f(?:\s|$))", re.I),
     "forced git push is blocked"),
    (re.compile(r"\bdocker(?:\s+|-)?compose\b(?:(?![;&|]).)*\bdown\b(?:(?![;&|]).)*(?:\s-v(?:\s|$)|--volumes\b)", re.I),
     "docker compose down -v/--volumes is blocked"),
    (re.compile(r"\bremove-item\b(?:(?![;&|]).)*(?:-recurse|-r)\b(?:(?![;&|]).)*-force\b", re.I),
     "destructive PowerShell Remove-Item recursive/force command is blocked"),
]

TOKEN_RE = re.compile(r"""(?:"([^"]+)"|'([^']+)'|([^\s;&|<>]+))""")


def command_tokens(command: str) -> list[str]:
    result = []
    for match in TOKEN_RE.finditer(command):
        token = next((group for group in match.groups() if group is not None), "")
        if token:
            result.append(token)
    return result


def get_arg(args: dict[str, Any], *names: str) -> Any:
    lowered = {str(key).lower(): value for key, value in args.items()}
    for name in names:
        if name.lower() in lowered:
            return lowered[name.lower()]
    return None


def check_tool_call(payload: dict[str, Any]) -> str | None:
    tool_call = payload.get("toolCall")
    if not isinstance(tool_call, dict):
        return "hook input is missing toolCall; refusing to run an unevaluated tool call"

    tool_name = str(tool_call.get("name", ""))
    args = tool_call.get("args")
    if not isinstance(args, dict):
        args = {}

    if tool_name in {"read_file", "write_file", "edit_file"}:
        path_value = get_arg(args, "Path", "path", "file_path", "filePath")
        paths = path_value if isinstance(path_value, list) else [path_value]
        for item in paths:
            if isinstance(item, str):
                reason = sensitive_path_reason(item)
                if reason:
                    return f"{tool_name} blocked for '{item}': {reason}"
        return None

    if tool_name == "run_command":
        command_value = get_arg(args, "CommandLine", "command", "cmd")
        command = command_value if isinstance(command_value, str) else ""
        for pattern, reason in DESTRUCTIVE_PATTERNS:
            if pattern.search(command):
                return f"run_command blocked: {reason}"

        for token in command_tokens(command):
            reason = sensitive_path_reason(token)
            if reason:
                return f"run_command blocked for sensitive path token '{token}': {reason}"

    return None


def main() -> int:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError("hook payload must be a JSON object")
    except (json.JSONDecodeError, ValueError) as exc:
        reason = f"guard policy could not parse Antigravity tool input: {exc}"
        print(reason, file=sys.stderr)
        emit("deny", reason)
        return 2

    violation = check_tool_call(payload)
    if violation:
        print(f"InfraPulse guard policy: {violation}", file=sys.stderr)
        emit("deny", violation)
        return 2

    emit("allow", "InfraPulse file-access and destructive-command checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
