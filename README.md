# Distributed Reliability Lab

This public snapshot includes the lab source, tests, and reproducible evidence. It does not expose the original development history. CI runs in this repository verify the public source independently.

A reproducible, isolated reliability laboratory for a synthetic stock-reservation
workflow. **M1** established the FastAPI → PostgreSQL → Redis Streams → worker
path. **M2** verifies request idempotency and stock conservation under
concurrency. **M3** adds bounded dependency recovery and verifies the lab's own
Redis link, worker restart and stream-reset scenarios. No accounts, external systems, or real user data are required.

## Quick start

Requirements: Python 3 and Docker with Compose v2. Pick a fresh project name for each test run:

```sh
export COMPOSE_PROJECT_NAME=lab-demo
python3 scripts/bootstrap-fixtures.py
docker compose build api relay worker migrate test
docker compose up -d --wait api
docker compose run --rm --no-deps test pytest -p no:cacheprovider tests/unit tests/integration
docker compose up -d --wait relay worker
docker compose run --rm --no-deps test pytest -p no:cacheprovider tests/e2e
docker compose down --volumes --remove-orphans
```

Run integration tests before starting the background worker so the database races
are controlled by the test. The last command removes only the named lab project
and its synthetic data. To expose the API for manual exploration, use the loopback-only demo override:

```sh
docker compose -f compose.yaml -f compose.demo.yaml up -d --wait api relay worker
curl --fail http://127.0.0.1:8080/ready
. ./.env
curl --fail -H 'Content-Type: application/json' \
  -H "Authorization: Bearer ${LAB_CLIENT_A_TOKEN}" -H 'Idempotency-Key: demo-order-1' \
  -d '{"sku":"demo-widget","quantity":1}' http://127.0.0.1:8080/orders
# Read the order at /orders/<id>; it eventually becomes RESERVED.
docker compose -f compose.yaml -f compose.demo.yaml down --volumes
```

## HTTP idempotency and lab boundaries

For retryable writes, supply a generated fixture `Authorization: Bearer`
credential and an `Idempotency-Key` (1–128 ASCII letters, digits, dots,
underscores or hyphens). The credential binds the request to one of two
synthetic principals; a caller does not choose its own scope. The tokens are
disposable, generated in an ignored file and never printed. This is not a
general-purpose identity service. Requests with neither header keep the M1
behavior but have no HTTP idempotency guarantee.

A key is scoped to one client. Reusing the key and canonical request returns
the same committed order ID and its current state. Reusing the key with a
different request returns HTTP 409. The outbox event ID is independent from
the HTTP key. Redis may deliver more than once; the reservation still applies
at most once in PostgreSQL.

The app and tests reject arbitrary dependency destinations. Compose uses its
fixed internal service names. Manual cloud verification may use a disposable
loopback instance on ports 20000–29999 and the database named `lab`, or port
8080 for the optional loopback API demo. Credentials, URI options, external
hosts, redirects and workstation-wide proxies are not supported by this lab.

## Dedicated resilience run

Use a **new disposable project**, with no other workload or external endpoints:

```sh
export COMPOSE_PROJECT_NAME=lab-resilience
python3 scripts/bootstrap-fixtures.py
docker compose build api test
docker compose -f compose.yaml -f compose.resilience.yaml up -d --wait api
docker compose -f compose.yaml -f compose.resilience.yaml run --rm --no-deps test pytest -p no:cacheprovider tests/resilience
docker compose -f compose.yaml -f compose.resilience.yaml down --volumes --remove-orphans
```

The overlay exposes no ports. Toxiproxy has exactly one fixed internal Redis
link, and its control endpoint is reachable only inside the disposable
stack (there is no host binding). Do not combine this profile with the demo
profile or start the default worker/relay alongside its controlled test
processes. Tests confirm a link impairment, remove it in `finally`, and
verify the successful restored operation. The stream-reset fixture touches
only this stack's named stream. CI uses a separate fresh project for these
tests and tears it down even on failure.

## Observability and bounded performance

The observability overlay keeps Prometheus, Grafana and workload generation on
the internal Compose network with **no host ports**. It provisions the
`Distributed Reliability Lab` dashboard with throughput, handler latency,
server errors, backlog and age, retries, circuit state, and scrape health.
HTTP metrics use fixed route templates (never IDs); the dashboard is a
server-side operational view, not a client availability measurement.

```sh
export COMPOSE_PROJECT_NAME=lab-performance LAB_REVISION="$(git rev-parse HEAD)"
python3 scripts/bootstrap-fixtures.py
docker compose build migrate api relay worker test
docker compose -f compose.yaml -f compose.observability.yaml up -d --wait api relay worker prometheus grafana
docker compose -f compose.yaml -f compose.observability.yaml run --rm --no-deps test python -m reliability_lab.check_monitoring
docker compose -f compose.yaml -f compose.observability.yaml run --rm --no-deps test python -m reliability_lab.performance --profile smoke
docker compose -f compose.yaml -f compose.observability.yaml down --volumes --remove-orphans
```

Use a fresh private lab with the full seeded stock for each reference run.
The normal profile alternates creates and reads of synthetic orders, validates
the submitted quantity and returned ID, and expects no inventory rejection.
Unplanned rejection and malformed contract responses count as failures.
Only a negative business case declared up front could count its expected
rejection as good; the supplied profiles do not include one.

| Run | Fixed conditions | Interpretation |
|---|---|---|
| Smoke | 2 users, 1 s warm-up, 4 s measured, at most 10 requests/s | CI flow and reporting only; not an SLO sample |
| Baseline | 20 users, 200 ms think time, at most 100 requests/s, 60 s warm-up plus 300 s measured, 1,000 requests minimum | Reference comparison only on a dedicated runner. A shared runner or too few requests yields `inconclusive` |
| Stress envelope | 5, 10 and 20 users for 10 s each, never above 100 requests/s | Fixed exploratory envelope with per-stage statistics; not a claim about saturation beyond the cap |

Looptime limits are fixed, redirects/proxy environment forwarding are disabled,
and no external host or arbitrary workload is accepted. A reference benchmark
can be explicitly qualified with `--profile baseline --dedicated-reference`
only outside CI and with a complete Git SHA in `LAB_REVISION`. Record the
runner's CPU/memory allocation separately if not provided by its environment.

The baseline objectives are at least 99.5% eligible requests succeeding and
at least 95% succeeding within 300 ms. Every measured attempt is included:
timeouts, 429, 5xx, wrong contract and transport failures cannot improve the
denominator. p50/p95/p99 describe observed latency including failed attempts;
throughput is measured requests divided by the fixed measurement window.

An **offline recovery evaluator** is available via
`python -m reliability_lab.recovery_report` with JSON on stdin. Supply
`source` (`synthetic` or `measured_lab`), independently observed
`restored_at` and `drained_at` in elapsed seconds, `invariants_intact`,
and `observations` (objects with `at_seconds`, `latency_seconds`
and `outcome`). It does not generate traffic or faults. A recovery claim needs
the backlog gone, intact invariants, and two consecutive 10 s windows with
at least 100 attempts each, meeting both objectives, with the second window
ending no earlier than backlog drain and within 60 s of verified restoration.
Without enough adjacent evidence the result is inconclusive; a verified late
drain or invariant violation is a failure. No combined performance/fault run
or production SLA is implied by evaluator tests or ordinary load reports.

## Verification

- **Unit**: request validation and stable transport identifiers.
- **Integration**: real PostgreSQL, order/outbox persistence and real reservation
  transactions, locked PostgreSQL backends contending for the last unit or the
  same event, SQL constraints, and a sequential Hypothesis stock model.
- **E2E**: real HTTP API through both real data stores and a separate worker.
  A bounded poll waits for a terminal state with no mocks. Separate clients
  exercise real concurrent HTTP replay and conflicting uses of one key.
- **Resilience**: runs the fixed local proxy's latency, timeout and link cut;
  observes the worker/relay circuits open and automatic recovery; checks
  pre/post-commit process restart, exclusive relay claims and stream loss.
- **Metrics/performance**: fixed-path HTTP/process metrics, a live exporter
  scrape, client accounting and recovery evaluation, and bounded flow smoke.
- **CI**: builds the non-root runtime image without test dependencies, starts the
  stack, runs all suites, and always removes the disposable project.

The lab trust configuration is **not** a production deployment template. With
the default Compose file, no service exposes a port to the host. The optional
demo publishes just the HTTP API on loopback. Do not mount real credentials or
data. Do not direct lab traffic to other systems.

See [architecture and milestone boundaries](docs/architecture.md). The [engineering workflow](docs/engineering-workflow.md) explains the independent review, test gates and evidence for each milestone.

## Reproduce the final demo

Start with the [fresh-checkout runbook](docs/runbook.md), then read the
[architecture and commit/ACK sequence](docs/architecture.md). A successful
GitHub Actions run publishes a JSON/HTML pair under **Artifacts**.
The files report the tested revision, samples and observable limits; they are
not production availability or capacity claims.

The worker uses Redis 8.2 acknowledgement with conditional deletion after durable SQL
commit. Unread and pending deliveries remain available. PostgreSQL retains the
orders and outbox for recovery. Migration startup checks applied SQL hashes and
records hashes for unchanged pre-existing published migrations.
