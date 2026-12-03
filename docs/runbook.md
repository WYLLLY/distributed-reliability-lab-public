# Disposable lab runbook

## Verify a fresh checkout

Use a fresh clone on a dedicated local machine with Git, Linux Docker and the
Compose plugin, and Python 3 for the fixture bootstrap. Do not copy an existing
`.env` or point any connection at a shared or production service. Commands
below assume the repository root and Bash. Container builds download pinned
images and locked Python dependencies; runtime traffic uses the fixed private
lab, with no arbitrary target or credentials.

```bash
export COMPOSE_PROJECT_NAME="p10-demo-$$"
python3 scripts/bootstrap-fixtures.py
docker compose config --quiet
docker compose build api relay worker migrate test
docker compose up -d --wait api
docker compose run --rm --no-deps test pytest -p no:cacheprovider tests/unit tests/integration
docker compose up -d --wait relay worker
docker compose run --rm --no-deps test pytest -p no:cacheprovider tests/e2e
```

Verify monitoring and capture a machine-readable report plus a static,
self-contained copy. Run both commands and verify the exit codes before sharing
either file. The HTML embeds the SHA-256 of the original JSON bytes, not a
signature or an independently computed verdict. The CI run records the same
pair as a downloadable artifact on both pull requests and main.

```bash
set -e
export LAB_REVISION="$(git rev-parse HEAD)"
mkdir -p test-results
obs=(docker compose -f compose.yaml -f compose.observability.yaml)
"${obs[@]}" up -d --wait prometheus grafana api relay worker
"${obs[@]}" run --rm --no-deps test python -m reliability_lab.check_monitoring
"${obs[@]}" run --rm --no-deps -T test python -m reliability_lab.performance --profile smoke > test-results/smoke.json
"${obs[@]}" run --rm --no-deps -T test python -m reliability_lab.demo_report /dev/stdin < test-results/smoke.json > test-results/smoke.html
sha256sum test-results/smoke.json
```

Open `test-results/smoke.html` in a browser. It needs no server, JavaScript,
external fonts or network connection. A smoke report checks that synthetic
requests work and that evidence can be produced; it does not evaluate SLOs.

Run recovery tests on a **different disposable project**. They positively
check interruption/restoration and invariant preservation; this does not
measure recovery under concurrent load. Use a uniquely named project each
time and remove only its volumes.

```bash
res=(docker compose -p "p10-recovery-$$" -f compose.yaml -f compose.resilience.yaml)
"${res[@]}" up -d --wait api
"${res[@]}" run --rm --no-deps test pytest -p no:cacheprovider tests/resilience
"${res[@]}" down --volumes --remove-orphans
"${obs[@]}" down --volumes --remove-orphans
```

Volume removal deletes the disposable lab state. Run the respective cleanup
even if a prior command fails (in CI it runs unconditionally). The
observability profile publishes no host ports.

## Diagnose the lab

| Symptom | First check | Interpretation |
|---|---|---|
| Compose never becomes ready | `docker compose ps --all`; inspect `migrate`, then `api` logs | FastAPI readiness is not proof that the worker has processed an order. |
| Order stays WAITING | Check relay and worker logs, overdue backlog age, source-up gauges and retry/circuit metrics | An open circuit is temporary protection; do not mark an event complete manually. |
| Backlog is missing rather than zero | Inspect Prometheus source-up and target health | Missing data is not zero pending work. |
| Smoke job fails | Read raw JSON status, errors and sample count; inspect API and DB readiness | This is not a reference SLO result. Reproduce in a fresh stack before drawing conclusions. |
| Duplicate request returns 409 | Compare the effective SKU and quantity for the original fixture identity and key | A changed payload is rejected; same-key retries must preserve payload. |
| Lost Redis state | Let the relay republish still-WAITING work; confirm final order status and single reservation via the resilience tests | PostgreSQL remains the source of truth. This is not a PostgreSQL backup/restore runbook. |

Never paste generated fixture credentials or the interpolated Compose
configuration into an issue, report, or CI artifact. Never run these controls
or workloads against an externally hosted system. If you reuse a workspace,
use a new Compose project and do not assume seed data is pristine.
