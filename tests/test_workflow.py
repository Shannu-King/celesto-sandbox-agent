"""Tests for the 10-step sandbox workflow, cleanup guarantees, and step 7 rollback."""

from __future__ import annotations

import json
from pathlib import Path

from app.agent.safety_hooks import CommandAuditHook
from app.agent.workflow import run_pr_triage_workflow
from app.sandbox.celesto_driver import CelestoSandboxManager

FIXTURE_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "sample_pr_repo"


def test_workflow_succeeds_and_cleans_up(tmp_path: Path) -> None:
    log_path = tmp_path / "commands.jsonl"
    manager = CelestoSandboxManager(audit_hook=CommandAuditHook(log_path))
    result = run_pr_triage_workflow(manager, FIXTURE_DIR, sandbox_name="sbx-wfsucc01")

    assert result.success is True
    assert result.cleanup_done is True
    assert result.cleanup_reason == "success"
    assert result.steps_completed == 10
    assert manager._active_sandboxes == {}


def test_workflow_step7_rollback_recovers(tmp_path: Path) -> None:
    log_path = tmp_path / "commands.jsonl"
    trace_path = tmp_path / "failure_trace.jsonl"
    manager = CelestoSandboxManager(audit_hook=CommandAuditHook(log_path))
    result = run_pr_triage_workflow(
        manager,
        FIXTURE_DIR,
        sandbox_name="sbx-wfrlbk02",
        inject_step7_failure=True,
        trace_output_path=trace_path,
    )

    assert result.success is True
    assert result.cleanup_done is True
    lines = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines()]
    assert any(row["event"] == "policy_applied" and row["policy"] == "rollback" for row in lines)


def test_workflow_cleans_up_on_failure_and_interrupt(tmp_path: Path) -> None:
    log_path = tmp_path / "commands.jsonl"
    manager = CelestoSandboxManager(audit_hook=CommandAuditHook(log_path))

    fail_res = run_pr_triage_workflow(
        manager,
        FIXTURE_DIR,
        sandbox_name="sbx-wffail03",
        fail_permanently_at_step=7,
    )
    assert fail_res.success is False
    assert fail_res.cleanup_done is True
    assert fail_res.cleanup_reason == "failure"
    assert manager._active_sandboxes == {}

    intr_res = run_pr_triage_workflow(
        manager,
        FIXTURE_DIR,
        sandbox_name="sbx-wfintr04",
        interrupt_at_step=4,
    )
    assert intr_res.success is False
    assert intr_res.cleanup_done is True
    assert intr_res.cleanup_reason == "interrupt"
    assert manager._active_sandboxes == {}
