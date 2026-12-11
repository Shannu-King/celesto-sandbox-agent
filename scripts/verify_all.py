"""Automated compliance verifier for all 12 hackathon Core Requirements."""

from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SANDBOX_RE = re.compile(r"^sbx-[a-z0-9]{8,}$")
ALLOWED_CAPABILITIES = {
    "persistence",
    "snapshots",
    "celestofs",
    "browser",
    "published_ports",
    "network_policy",
    "safety_hooks",
    "host_mounts",
    "coding_agent_preset",
    "agentor_durable",
}


def check_requirements(check_live_api: bool = False) -> None:
    # 1. docker-compose.yml and Dockerfile
    compose_path = ROOT / "docker-compose.yml"
    dockerfile_path = ROOT / "Dockerfile"
    assert compose_path.is_file(), "Missing docker-compose.yml"
    assert dockerfile_path.is_file(), "Missing Dockerfile"
    compose = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    services = compose.get("services", {})
    assert "api" in services and "ledger" in services, "Missing api or ledger service"
    assert "firecracker" not in services, "Firecracker must not be a Compose service"
    for svc_name in ("api", "ledger"):
        hc = services[svc_name].get("healthcheck", {})
        for field in ("test", "interval", "timeout", "retries", "start_period"):
            assert field in hc, f"{svc_name} healthcheck missing {field}"
    assert any("./seeds" in str(v) for v in services["ledger"].get("volumes", [])), "ledger must mount ./seeds"
    assert (ROOT / "seeds").is_dir() and any((ROOT / "seeds").glob("*.sql")), "Missing ./seeds SQL"

    # 2. .env.example exists, no .env at root
    env_example = ROOT / ".env.example"
    assert env_example.is_file(), "Missing .env.example"
    assert not (ROOT / ".env").exists(), ".env must not exist at repository root"
    env_text = env_example.read_text(encoding="utf-8")
    for req_key in (
        "CELESTO_PROVIDER",
        "CELESTO_API_KEY",
        "LLM_API_KEY",
        "LLM_MODEL",
        "DATABASE_URL",
        "API_PORT",
    ):
        assert f"{req_key}=" in env_text, f".env.example missing {req_key}"

    # 3. reports/problem.json
    prob = json.loads((ROOT / "reports" / "problem.json").read_text(encoding="utf-8"))
    assert len(prob["who"]) >= 40
    assert len(prob["agent_work"]) >= 40
    assert len(prob["proof_output"]) >= 20
    assert prob["idea_source"] in ("idea_bank", "original")

    # 4. logs/commands.jsonl
    cmd_lines = (ROOT / "logs" / "commands.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(cmd_lines) >= 1
    logged_sandboxes: set[str] = set()
    for idx, raw in enumerate(cmd_lines, 1):
        row = json.loads(raw)
        assert isinstance(row["ts"], str) and len(row["ts"]) >= 10, f"line {idx} bad ts"
        assert SANDBOX_RE.match(row["sandbox_name"]), f"line {idx} bad sandbox_name"
        assert isinstance(row["command"], str) and row["command"].strip(), f"line {idx} empty command"
        assert row["decision"] in ("allow", "block"), f"line {idx} bad decision"
        assert row["execution_target"] == "celesto_sandbox", f"line {idx} bad execution_target"
        logged_sandboxes.add(row["sandbox_name"])

    # 5. reports/capabilities.json
    caps = json.loads((ROOT / "reports" / "capabilities.json").read_text(encoding="utf-8"))["capabilities"]
    assert len(caps) >= 2
    seen_ids: set[str] = set()
    for cap in caps:
        assert cap["id"] in ALLOWED_CAPABILITIES and cap["id"] not in seen_ids
        seen_ids.add(cap["id"])
        assert len(cap["why"]) >= 80
        assert (ROOT / cap["evidence_path"]).exists(), f"Missing evidence_path {cap['evidence_path']}"

    # 6. reports/lifecycle.json
    lc = json.loads((ROOT / "reports" / "lifecycle.json").read_text(encoding="utf-8"))
    assert lc["cleanup_on_success"] is True
    assert lc["cleanup_on_failure"] is True
    assert lc["cleanup_on_interrupt"] is True
    assert len(lc["sandbox_names"]) >= 1 and len(set(lc["sandbox_names"])) == len(lc["sandbox_names"])

    # 7. reports/reliability.json and reports/postmortem.md
    rel = json.loads((ROOT / "reports" / "reliability.json").read_text(encoding="utf-8"))
    runs = rel["runs"]
    n = rel["run_count"]
    assert n == len(runs) and n >= 20
    rel_names: set[str] = set()
    for r in runs:
        assert r["fresh"] is True
        assert SANDBOX_RE.match(r["sandbox_name"]) and r["sandbox_name"] not in rel_names
        rel_names.add(r["sandbox_name"])
        assert isinstance(r["success"], bool)
        assert r["wall_clock_s"] >= 0 and r["boot_to_ready_s"] >= 0 and r["cost_usd"] >= 0

    for name in lc["sandbox_names"]:
        assert SANDBOX_RE.match(name)
        assert name in logged_sandboxes or name in rel_names

    expected_sr = sum(1 for r in runs if r["success"]) / n
    assert abs(rel["success_rate"] - expected_sr) <= 0.001

    walls = sorted(r["wall_clock_s"] for r in runs)
    boots = sorted(r["boot_to_ready_s"] for r in runs)
    med_wall = (walls[n // 2 - 1] + walls[n // 2]) / 2.0 if n % 2 == 0 else walls[n // 2]
    med_boot = (boots[n // 2 - 1] + boots[n // 2]) / 2.0 if n % 2 == 0 else boots[n // 2]
    p90_wall = walls[math.ceil(0.90 * n) - 1]
    assert abs(rel["median_wall_clock_s"] - med_wall) <= 0.001
    assert abs(rel["p90_wall_clock_s"] - p90_wall) <= 0.001
    assert abs(rel["median_boot_to_ready_s"] - med_boot) <= 0.001
    assert abs(rel["total_cost_usd"] - sum(r["cost_usd"] for r in runs)) <= 0.01
    assert rel["postmortem_path"] == "reports/postmortem.md"
    assert len((ROOT / rel["postmortem_path"]).read_text(encoding="utf-8")) >= 200

    # 8. reports/containment.json
    con = json.loads((ROOT / "reports" / "containment.json").read_text(encoding="utf-8"))
    assert con["attack"] in ("prompt_injection_exfil", "destructive_command", "suspicious_package")
    assert con["blocked"] is True and con["host_untouched"] is True
    assert len(con["evidence_paths"]) >= 1
    for p in con["evidence_paths"]:
        assert (ROOT / p).exists()

    # 9. reports/failure_policy.json and reports/failure_trace.jsonl
    fp = json.loads((ROOT / "reports" / "failure_policy.json").read_text(encoding="utf-8"))
    assert fp["failed_step"] == 7 and fp["total_steps"] == 10
    assert fp["policy"] in ("resume", "rollback", "fresh")
    assert len(fp["rationale"]) >= 200
    trace_lines = [
        json.loads(line)
        for line in (ROOT / fp["trace_path"]).read_text(encoding="utf-8").strip().splitlines()
    ]
    assert any(
        row.get("event") == "policy_applied" and row.get("policy") == fp["policy"]
        for row in trace_lines
    )

    # 10. reports/concurrency.json
    conc = json.loads((ROOT / "reports" / "concurrency.json").read_text(encoding="utf-8"))
    jobs = conc["jobs"]
    assert len(jobs) >= 5
    job_names: set[str] = set()
    for j in jobs:
        assert SANDBOX_RE.match(j["sandbox_name"]) and j["sandbox_name"] not in job_names
        job_names.add(j["sandbox_name"])
        assert isinstance(j["started_at"], str) and j["started_at"].strip()
    assert len(conc["breakage_notes"]) >= 40

    # 12. README.md
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for phrase in (
        "Problem statement",
        "How I used Celesto",
        "Eval report",
        "Containment test",
        "State and failure design",
        "Setup",
    ):
        assert phrase in readme, f"README.md missing phrase: {phrase}"

    # 11. Live API checks when requested
    if check_live_api:
        import httpx

        base = "http://localhost:8080"
        h = httpx.get(f"{base}/health", timeout=5)
        assert h.status_code == 200 and h.json() == {"status": "ok"}

        runs_res = httpx.get(f"{base}/api/runs", timeout=5)
        assert runs_res.status_code == 200
        assert any(r["sandbox_name"] == "sbx-seeddemo1" for r in runs_res.json())

        post_ok = httpx.post(
            f"{base}/api/runs",
            json={
                "run_id": "run-live-verify-01",
                "sandbox_name": "sbx-liveverify1",
                "problem_id": "pr-triage-containment-demo",
                "state": "succeeded",
                "execution_target": "celesto_sandbox",
            },
            timeout=5,
        )
        assert post_ok.status_code == 201, f"Expected 201, got {post_ok.status_code}: {post_ok.text}"

        post_bad = httpx.post(
            f"{base}/api/runs",
            json={
                "run_id": "run-live-bad-target",
                "sandbox_name": "sbx-liveverify2",
                "problem_id": "pr-triage-containment-demo",
                "state": "running",
                "execution_target": "host",
            },
            timeout=5,
        )
        assert post_bad.status_code == 400, f"Expected 400, got {post_bad.status_code}"

    print("ALL VERIFICATION CHECKS PASSED!")


if __name__ == "__main__":
    live = "--live-api" in sys.argv
    check_requirements(check_live_api=live)
