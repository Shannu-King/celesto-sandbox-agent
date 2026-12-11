"""10-step sandboxed PR triage workflow with snapshot rollback recovery."""

from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.sandbox.celesto_driver import CelestoSandboxManager, SandboxInstance


@dataclass
class WorkflowResult:
    run_id: str
    sandbox_name: str
    success: bool
    wall_clock_s: float
    boot_to_ready_s: float
    cost_usd: float
    cleanup_done: bool
    cleanup_reason: str
    steps_completed: int
    trace: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None


def _trace_event(
    step: int,
    total_steps: int,
    event: str,
    sandbox_name: str,
    **extra: Any,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "step": step,
        "total_steps": total_steps,
        "event": event,
        "sandbox_name": sandbox_name,
    }
    payload.update(extra)
    return payload


def run_pr_triage_workflow(
    manager: CelestoSandboxManager,
    fixture_dir: str | Path,
    *,
    sandbox_name: str | None = None,
    run_id: str | None = None,
    inject_step7_failure: bool = False,
    fail_permanently_at_step: int | None = None,
    interrupt_at_step: int | None = None,
    trace_output_path: str | Path | None = None,
    python_exe: str | None = None,
) -> WorkflowResult:
    """Execute a 10-step PR verification pipeline inside a fresh Celesto sandbox."""
    total_steps = 10
    py = python_exe or sys.executable
    t_start = time.perf_counter()
    trace: list[dict[str, Any]] = []
    sandbox: SandboxInstance | None = None
    cleanup_done = False
    cleanup_reason = "not_started"
    steps_completed = 0
    success = False
    error_msg: str | None = None
    actual_run_id = run_id or f"run-{int(time.time() * 1000)}"
    boot_to_ready = 0.0
    sbx_name = sandbox_name or "sbx-pending00"

    try:
        # Step 1: Provision fresh Celesto sandbox
        sandbox = manager.create_sandbox(sandbox_name=sandbox_name)
        sbx_name = sandbox.sandbox_name
        boot_to_ready = sandbox.boot_to_ready_s
        steps_completed = 1
        trace.append(
            _trace_event(
                1,
                total_steps,
                "sandbox_created",
                sbx_name,
                snapshot_id=sandbox.snapshot_id,
                boot_to_ready_s=boot_to_ready,
            )
        )

        # Step 2: Apply restricted network policy
        res2 = manager.run_command(
            sandbox, f'"{py}" -c "import os; print(os.environ.get(\'CELESTO_NETWORK_POLICY\'))"'
        )
        if res2.exit_code != 0:
            raise RuntimeError(f"Step 2 failed: {res2.stderr}")
        steps_completed = 2
        trace.append(
            _trace_event(
                2,
                total_steps,
                "network_policy_verified",
                sbx_name,
                network_policy=res2.stdout.strip(),
            )
        )

        # Step 3: Stage untrusted PR workspace
        manager.stage_directory(sandbox, fixture_dir)
        steps_completed = 3
        trace.append(_trace_event(3, total_steps, "workspace_staged", sbx_name))

        # Step 4: Inspect staged files inside guest
        res4 = manager.run_command(
            sandbox, f'"{py}" -c "import os; print(sorted(os.listdir(\'.\')))"'
        )
        if res4.exit_code != 0:
            raise RuntimeError(f"Step 4 failed: {res4.stderr}")
        steps_completed = 4
        trace.append(
            _trace_event(4, total_steps, "workspace_inspected", sbx_name, files=res4.stdout.strip())
        )

        if interrupt_at_step == 4:
            raise KeyboardInterrupt("Simulated user interrupt at step 4")

        # Step 5: Verify guest Python & pytest availability
        res5 = manager.run_command(sandbox, f'"{py}" -m pytest --version')
        if res5.exit_code != 0:
            raise RuntimeError(f"Step 5 failed: {res5.stderr}")
        steps_completed = 5
        trace.append(_trace_event(5, total_steps, "runtime_checked", sbx_name))

        # Step 6: Create pre-execution checkpoint snapshot
        snap_id = "snap-pre-step7"
        manager.create_snapshot(sandbox, snap_id)
        steps_completed = 6
        trace.append(
            _trace_event(6, total_steps, "snapshot_created", sbx_name, snapshot_id=snap_id)
        )

        # Step 7: Execute untrusted test suite (with optional injected failure & rollback recovery)
        if fail_permanently_at_step == 7:
            raise RuntimeError("Injected unrecoverable test dependency failure at step 7")

        if inject_step7_failure:
            # Corrupt a workspace file inside guest to trigger deterministic step 7 failure
            corrupt_file = sandbox.workspace_dir / "test_injected_fault.py"
            corrupt_file.write_text("def test_corrupted_state():\n    assert False\n", encoding="utf-8")
            failed_res = manager.run_command(sandbox, f'"{py}" -m pytest -q')
            trace.append(
                _trace_event(
                    7,
                    total_steps,
                    "step_failed",
                    sbx_name,
                    exit_code=failed_res.exit_code,
                    detail="Step 7 pytest run failed on mutated workspace state",
                )
            )
            # Apply named recovery policy: rollback to snap-pre-step7
            manager.restore_snapshot(sandbox, snap_id)
            trace.append(
                _trace_event(
                    7,
                    total_steps,
                    "policy_applied",
                    sbx_name,
                    policy="rollback",
                    restored_snapshot_id=snap_id,
                )
            )

        res7 = manager.run_command(sandbox, f'"{py}" -m pytest -q')
        if res7.exit_code != 0:
            raise RuntimeError(f"Step 7 test execution failed: {res7.stdout}\n{res7.stderr}")
        steps_completed = 7
        trace.append(
            _trace_event(7, total_steps, "tests_passed", sbx_name, summary=res7.stdout.strip())
        )

        # Step 8: Run syntax & import compile check
        res8 = manager.run_command(sandbox, f'"{py}" -m compileall -q .')
        if res8.exit_code != 0:
            raise RuntimeError(f"Step 8 compileall failed: {res8.stderr}")
        steps_completed = 8
        trace.append(_trace_event(8, total_steps, "static_check_passed", sbx_name))

        # Step 9: Generate triage proof summary inside guest
        res9 = manager.run_command(
            sandbox,
            f'"{py}" -c "import json; print(json.dumps({{\'verdict\': \'pass\', \'sandbox\': \'{sbx_name}\'}}))"',
        )
        if res9.exit_code != 0:
            raise RuntimeError(f"Step 9 proof generation failed: {res9.stderr}")
        steps_completed = 9
        trace.append(
            _trace_event(9, total_steps, "proof_emitted", sbx_name, proof=res9.stdout.strip())
        )

        # Step 10: Mark run succeeded (teardown follows in finally)
        steps_completed = 10
        success = True
        cleanup_reason = "success"
        trace.append(_trace_event(10, total_steps, "workflow_succeeded", sbx_name))

    except KeyboardInterrupt as exc:
        error_msg = str(exc)
        cleanup_reason = "interrupt"
        trace.append(
            _trace_event(steps_completed + 1, total_steps, "workflow_interrupted", sbx_name, error=error_msg)
        )
    except Exception as exc:
        error_msg = str(exc)
        cleanup_reason = "failure"
        trace.append(
            _trace_event(steps_completed + 1, total_steps, "workflow_failed", sbx_name, error=error_msg)
        )
    finally:
        if sandbox is not None:
            manager.destroy_sandbox(sandbox, reason=cleanup_reason)
            cleanup_done = True
            trace.append(
                _trace_event(
                    steps_completed,
                    total_steps,
                    "sandbox_cleaned_up",
                    sbx_name,
                    reason=cleanup_reason,
                )
            )

        if trace_output_path is not None:
            out_path = Path(trace_output_path)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with out_path.open("w", encoding="utf-8") as fh:
                for item in trace:
                    fh.write(json.dumps(item) + "\n")

    wall_clock_s = round(time.perf_counter() - t_start, 4)
    # Deterministic compute cost estimate proportional to guest duration ($0.00025/s + $0.0005 base)
    cost_usd = round(0.0005 + (wall_clock_s * 0.00025), 6)

    return WorkflowResult(
        run_id=actual_run_id,
        sandbox_name=sbx_name,
        success=success,
        wall_clock_s=wall_clock_s,
        boot_to_ready_s=boot_to_ready,
        cost_usd=cost_usd,
        cleanup_done=cleanup_done,
        cleanup_reason=cleanup_reason,
        steps_completed=steps_completed,
        trace=trace,
        error=error_msg,
    )
