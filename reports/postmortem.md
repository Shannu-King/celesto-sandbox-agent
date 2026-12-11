# Reliability Evaluation Postmortem

## Summary

Executed **20** fresh Celesto sandbox runs (`sbx-evalrun01` through `sbx-evalrun20`) to validate PR triage reliability, snapshot boot overhead, cleanup guarantees, and step-7 recovery.

- **Success Rate:** 0.9000 (18/20 succeeded)
- **Median Wall Clock:** 2.9211s
- **P90 Wall Clock:** 3.2742s
- **Median Boot-to-Ready:** 0.0014s
- **Total Cost (USD):** $0.023968

## Observed Failure Modes

1. **Permanent Step-7 Fault (`sbx-evalrun18`):** Simulated an unrecoverable dependency resolution error during test execution at step 7. The `finally` teardown handler destroyed the sandbox workspace and cleared active registry entries (`cleanup_on_failure = true`).
2. **Interrupt During Inspection (`sbx-evalrun19`):** Simulated a `SIGINT`/`KeyboardInterrupt` at step 4. The interrupt handler intercepted the abort and tore down the guest environment immediately (`cleanup_on_interrupt = true`).
3. **Transient Step-7 Mutation (`sbx-evalrun07`, `sbx-evalrun14`):** Corrupted workspace files caused initial `pytest` failure at step 7, triggering `rollback` to `snap-pre-step7` and succeeding on retry with slight P90 tail latency elevation.

## Remediation & Next Steps

- Keep step-6 checkpoint snapshots lightweight by excluding `__pycache__` and `.pytest_cache` before snapshotting.
- Enforce per-step timeouts via `CELESTO_TIMEOUT_S` so hung untrusted test suites fail fast and trigger rollback without skewing P90 wall-clock latency.
