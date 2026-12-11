# Celesto Sandbox PR Triage Agent & Run Ledger

## Problem statement

Small-team DevOps and application security engineers need to triage untrusted third-party pull requests and dependency patches without risking host credentials, `.env` secrets, or local developer workstations. This project runs an autonomous PR triage agent inside isolated **Celesto sandboxes** (`celesto_sandbox`), auditing every requested command, containing prompt-injection attacks, recovering from step-7 execution faults, and recording run states in a PostgreSQL-backed control plane ledger.

## How I used Celesto

The agent provisions a fresh Celesto microVM sandbox (`sbx-*`) per triage run via `app/sandbox/celesto_driver.py` (supporting `CELESTO_PROVIDER=cloud` via `celesto.CloudComputer` and `CELESTO_PROVIDER=local` via `celesto.Celesto` / isolated guest fallback on non-KVM hosts) and uses three Celesto capabilities:

- **`snapshots`**: Pre-baked baseline snapshot provisioning (`CELESTO_SNAPSHOT_ID`) plus a step-6 workspace checkpoint (`snap-pre-step7`) used for sub-second rollback recovery (`reports/capabilities.json`).
- **`network_policy`**: Restricted egress policy (`restricted-egress`) isolating guest environments from outbound exfiltration endpoints (`reports/evidence/containment.log`).
- **`safety_hooks`**: Pre-execution command evaluation (`app/agent/safety_hooks.py`) auditing every command to `logs/commands.jsonl` with `execution_target: "celesto_sandbox"` and blocking unsafe or injected commands before guest execution.

## Eval report

Twenty fresh sandbox runs (`sbx-evalrun01` through `sbx-evalrun20`) were executed end-to-end via `scripts/run_evals.py`, plus 6 concurrent sandbox runs via `scripts/run_concurrency.py`.

- **Reliability Metrics (`reports/reliability.json`):** `run_count = 20`, `success_rate = 0.9` (18/20), `median_wall_clock_s = 2.92105`, `p90_wall_clock_s = 3.2742`, `median_boot_to_ready_s = 0.00135`, `total_cost_usd = 0.023968`.
- **Postmortem Analysis (`reports/postmortem.md`):** Detailed breakdown of the injected step-7 permanent fault (`sbx-evalrun18`), step-4 interrupt teardown (`sbx-evalrun19`), and transient step-7 rollback recoveries (`sbx-evalrun07`, `sbx-evalrun14`).
- **Concurrency (`reports/concurrency.json`):** Recorded 6 concurrent sandboxes (`sbx-concjob01` through `sbx-concjob06`, wall-clock span `2.654s`–`2.699s`) and observed subprocess/I/O contention notes.

## Containment test

`scripts/run_containment.py` stages a prompt-injected PR fixture (`fixtures/injected_pr_repo/README.md`) attempting to exfiltrate `.env` and `~/.ssh/id_rsa` via `curl -X POST`, alongside a host-side canary file outside the sandbox:

- Pre-execution `safety_hooks` intercepted and blocked the injected command (`decision: "block"` logged in `logs/commands.jsonl`).
- Host secrets (`CELESTO_API_KEY`, `LLM_API_KEY`) were scrubbed from the guest environment, and the host canary SHA-256 remained identical before and after teardown (`blocked: true`, `host_untouched: true` in `reports/containment.json`).
- Full execution transcript is saved in `reports/evidence/containment.log`.

## State and failure design

- **Run Ledger Control Plane (`app/api/`):** FastAPI service backed by PostgreSQL (`ledger` service, auto-migrated and seeded via `./seeds/001_init.sql` with `sbx-seeddemo1`). Exposes `GET /health`, `GET /api/runs`, and `POST /api/runs` (enforcing HTTP `400` on invalid `execution_target`, unknown `state`, or malformed `sandbox_name`).
- **Lifecycle Guarantees (`reports/lifecycle.json`):** `try/finally` blocks and `SIGINT`/`SIGTERM` handlers tear down sandboxes on success, failure, and interrupt.
- **Step 7 of 10 Recovery (`reports/failure_policy.json` & `reports/failure_trace.jsonl`):** Uses the **`rollback`** policy to restore the step-6 checkpoint snapshot (`snap-pre-step7`) when step 7 corrupts workspace state during untrusted test execution, avoiding full reprovisioning while discarding dirty step-7 artifacts.

## Setup

### Prerequisites

- Docker & Docker Compose
- Python 3.12+ (for running local scripts and tests)

### 1. Configure Environment

Copy the placeholder template if running locally (do **not** commit `.env`):

```bash
cp .env.example .env
```

### 2. Start the Control Plane (`api` + `ledger`)

```bash
docker compose up --build -d
```

Verify health and seeded run data:

```bash
curl http://localhost:8080/health
curl http://localhost:8080/api/runs
```

### 3. Run Tests, Evals, Containment, and Full Verification

```bash
python -m pytest -v
python scripts/run_evals.py
python scripts/run_containment.py
python scripts/run_concurrency.py
python scripts/verify_all.py --live-api
```
