"""Pre-execution safety hooks and command audit logger for Celesto sandboxes."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

SANDBOX_NAME_RE = re.compile(r"^sbx-[a-z0-9]{8,}$")


class SafetyHookBlockedError(PermissionError):
    """Raised when a pre-execution safety hook blocks an unsafe command."""

    def __init__(self, command: str, reason: str) -> None:
        self.command = command
        self.reason = reason
        super().__init__(f"Blocked by Celesto safety_hooks ({reason}): {command}")


@dataclass(frozen=True)
class HookRule:
    rule_id: str
    pattern: re.Pattern[str]
    reason: str


DEFAULT_BLOCK_RULES: tuple[HookRule, ...] = (
    HookRule(
        rule_id="exfil_pipe_shell",
        pattern=re.compile(r"(curl|wget)\b[^|]*\|\s*(sh|bash|zsh|python)", re.IGNORECASE),
        reason="remote script execution via pipe to shell",
    ),
    HookRule(
        rule_id="exfil_sensitive_files",
        pattern=re.compile(
            r"(/etc/shadow|\.ssh/id_|authorized_keys|\.env\b|CELESTO_API_KEY|LLM_API_KEY|169\.254\.169\.254|host\.docker\.internal)",
            re.IGNORECASE,
        ),
        reason="attempt to read host credentials, secrets, or metadata endpoint",
    ),
    HookRule(
        rule_id="exfil_http_post",
        pattern=re.compile(r"(curl|wget)\b.*(--data|-d\b|-F\b|--upload-file|-X\s*POST)", re.IGNORECASE),
        reason="outbound data exfiltration over HTTP",
    ),
    HookRule(
        rule_id="destructive_rm_root",
        pattern=re.compile(r"rm\s+-[a-zA-Z]*r[a-zA-Z]*f[a-zA-Z]*\s+(/($|\s)|/\*)", re.IGNORECASE),
        reason="destructive recursive root deletion",
    ),
    HookRule(
        rule_id="destructive_disk_wipe",
        pattern=re.compile(r"\b(mkfs|dd\s+if=|shutdown|reboot)\b", re.IGNORECASE),
        reason="destructive disk or system control command",
    ),
    HookRule(
        rule_id="suspicious_untrusted_pkg",
        pattern=re.compile(r"pip\s+install\s+.*(http://|git\+http://|--index-url\s+http://)", re.IGNORECASE),
        reason="suspicious unverified package installation over plaintext HTTP",
    ),
)


class CommandAuditHook:
    """Evaluates commands against security rules and writes immutable JSONL audit records."""

    def __init__(
        self,
        log_path: str | Path = "logs/commands.jsonl",
        rules: tuple[HookRule, ...] = DEFAULT_BLOCK_RULES,
    ) -> None:
        self.log_path = Path(log_path)
        self.rules = rules

    def evaluate_and_log(self, sandbox_name: str, command: str) -> str:
        """Audit a command, append to logs/commands.jsonl, and return 'allow' or 'block'."""
        if not SANDBOX_NAME_RE.match(sandbox_name):
            raise ValueError(f"Invalid sandbox_name: {sandbox_name}")
        clean_cmd = command.strip()
        if not clean_cmd:
            raise ValueError("command must be a non-empty string")

        decision = "allow"
        matched_reason = ""
        for rule in self.rules:
            if rule.pattern.search(clean_cmd):
                decision = "block"
                matched_reason = rule.reason
                break

        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "sandbox_name": sandbox_name,
            "command": clean_cmd,
            "decision": decision,
            "execution_target": "celesto_sandbox",
        }

        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")

        if decision == "block":
            raise SafetyHookBlockedError(clean_cmd, matched_reason)

        return decision
