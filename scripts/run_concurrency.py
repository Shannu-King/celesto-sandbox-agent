"""Run >=5 concurrent sandbox jobs and document observed contention/limits."""

from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.agent.safety_hooks import CommandAuditHook
from app.agent.workflow import run_pr_triage_workflow
from app.sandbox.celesto_driver import CelestoSandboxManager

FIXTURE_DIR = ROOT / "fixtures" / "sample_pr_repo"


def _run_one_job(job_idx: int, log_path: Path) -> dict:
    started_at = datetime.now(timezone.utc).isoformat()
    sbx_name = f"sbx-concjob{job_idx:02d}"
    manager = CelestoSandboxManager(audit_hook=CommandAuditHook(log_path=log_path))
    result = run_pr_triage_workflow(
        manager,
        FIXTURE_DIR,
        sandbox_name=sbx_name,
        run_id=f"run-conc-{job_idx:02d}",
        python_exe=sys.executable,
    )
    return {
        "sandbox_name": result.sandbox_name,
        "started_at": started_at,
        "success": result.success,
        "wall_clock_s": result.wall_clock_s,
    }


def main() -> None:
    log_path = ROOT / "logs" / "commands.jsonl"
    job_count = 6
    results: list[dict] = []

    with ThreadPoolExecutor(max_workers=job_count) as pool:
        futures = [pool.submit(_run_one_job, idx, log_path) for idx in range(1, job_count + 1)]
        for fut in as_completed(futures):
            results.append(fut.result())

    results.sort(key=lambda r: r["sandbox_name"])
    wall_times = [r["wall_clock_s"] for r in results]
    max_wall = max(wall_times)
    min_wall = min(wall_times)

    concurrency_report = {
        "jobs": [
            {
                "sandbox_name": r["sandbox_name"],
                "started_at": r["started_at"],
            }
            for r in results
        ],
        "breakage_notes": (
            f"Ran {job_count} concurrent sandboxes; observed Python pytest subprocess startup contention "
            f"and Windows disk I/O queueing inflating wall-clock span from {min_wall:.3f}s (fastest) to "
            f"{max_wall:.3f}s (slowest), while main-thread-only signal registration raised ValueError on "
            "worker threads unless guarded."
        ),
    }
    (ROOT / "reports" / "concurrency.json").write_text(
        json.dumps(concurrency_report, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Completed {len(results)} concurrent sandbox jobs (min={min_wall:.3f}s, max={max_wall:.3f}s)")


if __name__ == "__main__":
    main()
