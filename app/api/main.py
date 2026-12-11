"""FastAPI application for the trusted Celesto run ledger control plane."""

from __future__ import annotations

from fastapi import Depends, FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.db import PostgresRunRepository, RunRepository
from app.api.models import HealthResponse, RunCreate, RunRecord
from app.config import get_settings


def get_repository() -> RunRepository:
    settings = get_settings()
    return PostgresRunRepository(settings.database_url)


def create_app(repo_override: RunRepository | None = None) -> FastAPI:
    app = FastAPI(
        title="Celesto Sandbox Run Ledger",
        version="0.1.0",
        description="Trusted control plane API for auditing and recording Celesto sandbox runs.",
    )

    if repo_override is not None:
        app.dependency_overrides[get_repository] = lambda: repo_override

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Return HTTP 400 (not 422) for invalid sandbox_name, state, or execution_target.
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": jsonable_encoder(exc.errors())},
        )

    @app.get("/health", response_model=HealthResponse, status_code=status.HTTP_200_OK)
    def health() -> HealthResponse:
        return HealthResponse(status="ok")

    @app.get("/api/runs", response_model=list[RunRecord], status_code=status.HTTP_200_OK)
    def list_runs(repo: RunRepository = Depends(get_repository)) -> list[RunRecord]:
        return repo.list_runs()

    @app.post("/api/runs", response_model=RunRecord, status_code=status.HTTP_201_CREATED)
    def create_run(
        payload: RunCreate,
        repo: RunRepository = Depends(get_repository),
    ) -> RunRecord:
        return repo.create_run(payload)

    return app


app = create_app()
