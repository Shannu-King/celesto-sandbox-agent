"""Unit and contract tests for the Run Ledger API."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.api.main import create_app
from app.api.models import RunCreate, RunRecord


class InMemoryRunRepository:
    def __init__(self) -> None:
        self._runs: dict[str, RunRecord] = {
            "run-seed-001": RunRecord(
                run_id="run-seed-001",
                sandbox_name="sbx-seeddemo1",
                problem_id="pr-triage-containment-demo",
                state="succeeded",
                execution_target="celesto_sandbox",
                created_at=datetime.now(timezone.utc),
                updated_at=datetime.now(timezone.utc),
            )
        }

    def check_ready(self) -> bool:
        return True

    def list_runs(self) -> list[RunRecord]:
        return list(self._runs.values())

    def create_run(self, payload: RunCreate) -> RunRecord:
        now = datetime.now(timezone.utc)
        rec = RunRecord(
            run_id=payload.run_id,
            sandbox_name=payload.sandbox_name,
            problem_id=payload.problem_id,
            state=payload.state,
            execution_target=payload.execution_target,
            created_at=now,
            updated_at=now,
        )
        self._runs[payload.run_id] = rec
        return rec


def _client() -> TestClient:
    return TestClient(create_app(repo_override=InMemoryRunRepository()))


def test_health_returns_ok() -> None:
    client = _client()
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_list_runs_includes_seeded_sandbox() -> None:
    client = _client()
    res = client.get("/api/runs")
    assert res.status_code == 200
    body = res.json()
    assert isinstance(body, list)
    assert any(row["sandbox_name"] == "sbx-seeddemo1" for row in body)


def test_create_run_valid_returns_201() -> None:
    client = _client()
    payload = {
        "run_id": "run-test-100",
        "sandbox_name": "sbx-testrun01",
        "problem_id": "pr-triage-containment-demo",
        "state": "succeeded",
        "execution_target": "celesto_sandbox",
    }
    res = client.post("/api/runs", json=payload)
    assert res.status_code == 201
    data = res.json()
    assert data["run_id"] == "run-test-100"
    assert data["sandbox_name"] == "sbx-testrun01"
    assert data["execution_target"] == "celesto_sandbox"


def test_create_run_rejects_host_execution_target_with_400() -> None:
    client = _client()
    payload = {
        "run_id": "run-bad-target",
        "sandbox_name": "sbx-testrun02",
        "problem_id": "pr-triage-containment-demo",
        "state": "running",
        "execution_target": "host",
    }
    res = client.post("/api/runs", json=payload)
    assert res.status_code == 400


def test_create_run_rejects_unknown_state_with_400() -> None:
    client = _client()
    payload = {
        "run_id": "run-bad-state",
        "sandbox_name": "sbx-testrun03",
        "problem_id": "pr-triage-containment-demo",
        "state": "paused",
        "execution_target": "celesto_sandbox",
    }
    res = client.post("/api/runs", json=payload)
    assert res.status_code == 400


def test_create_run_rejects_bad_sandbox_name_with_400() -> None:
    client = _client()
    for bad_name in ("host-box", "sbx-SHORT", "sbx-123", "vm-abcdefgh"):
        payload = {
            "run_id": f"run-bad-{bad_name}",
            "sandbox_name": bad_name,
            "problem_id": "pr-triage-containment-demo",
            "state": "created",
            "execution_target": "celesto_sandbox",
        }
        res = client.post("/api/runs", json=payload)
        assert res.status_code == 400
