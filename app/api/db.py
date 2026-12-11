"""PostgreSQL ledger repository using psycopg."""

from __future__ import annotations

from typing import Protocol

import psycopg
from psycopg.rows import dict_row

from app.api.models import RunCreate, RunRecord


class RunRepository(Protocol):
    def check_ready(self) -> bool: ...
    def list_runs(self) -> list[RunRecord]: ...
    def create_run(self, payload: RunCreate) -> RunRecord: ...


class PostgresRunRepository:
    def __init__(self, database_url: str) -> None:
        self._database_url = database_url

    def _connect(self) -> psycopg.Connection:
        return psycopg.connect(self._database_url, row_factory=dict_row, connect_timeout=5)

    def check_ready(self) -> bool:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1;")
                cur.fetchone()
        return True

    def list_runs(self) -> list[RunRecord]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT run_id, sandbox_name, problem_id, state, execution_target,
                           created_at, updated_at
                    FROM runs
                    ORDER BY created_at ASC, run_id ASC;
                    """
                )
                rows = cur.fetchall()
        return [RunRecord(**row) for row in rows]

    def create_run(self, payload: RunCreate) -> RunRecord:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO runs (run_id, sandbox_name, problem_id, state, execution_target)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (run_id) DO UPDATE SET
                        sandbox_name = EXCLUDED.sandbox_name,
                        problem_id = EXCLUDED.problem_id,
                        state = EXCLUDED.state,
                        execution_target = EXCLUDED.execution_target,
                        updated_at = NOW()
                    RETURNING run_id, sandbox_name, problem_id, state, execution_target,
                              created_at, updated_at;
                    """,
                    (
                        payload.run_id,
                        payload.sandbox_name,
                        payload.problem_id,
                        payload.state,
                        payload.execution_target,
                    ),
                )
                row = cur.fetchone()
            conn.commit()
        return RunRecord(**row)
