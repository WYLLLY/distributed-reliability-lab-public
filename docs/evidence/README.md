# M1 verification evidence

- **RED**, before implementing the contract: `pytest tests/unit`, exit 1.
  The scaffold accepted zero quantity and emitted an empty event payload.
  [Captured output](m1-red.txt).
- **GREEN**: Python 3.12.16; PostgreSQL 17.12 and Redis 8.0.2 on ephemeral
  loopback sockets; migrated and seeded twice; three separate service
  processes; real HTTP readiness probe. `pytest -q`: two unit tests,
  four PostgreSQL integration tests, and one unmocked real-stack E2E passed.
  [Captured output](m1-green.txt).
- **Runner limit**: Docker was not available on the development executor.
  The image build and exact Compose topology must pass on GitHub Actions
  before publication. The local process-level tests are not evidence that
  Docker itself ran.
- Infrastructure setup errors are not counted as behavioral RED.

# M2 verification evidence

- **Behavioral RED**: two independent HTTP requests reached locked PostgreSQL
  backends; both returned 202 but the same key created two different IDs on M1.
  [Captured output](m2-red.txt).
- **Identity RED**: presenting a caller-selected scope without a fixture token
  returned 202 instead of 401 before the fixture authentication was added.
  [Captured output](m2-identity-red.txt).
- **GREEN**: Python 3.12.16; PostgreSQL 17.12 and Redis 8.0.2 on ephemeral
  loopback sockets. Fresh DB and a second migration/seed invocation completed.
  **22 unit and 8 PostgreSQL integration tests**, including the deterministic
  last-item and duplicate-event races, database constraints and the sequential
  Hypothesis model. [Captured output](m2-green-unit-integration.txt).
  **4 unmocked HTTP E2E tests**, including the authorization gate, same-key
  conflict/replay and the actual asynchronous order flow.
  [Captured output](m2-green-e2e.txt).
- Exact Compose runtime remains a GitHub Actions gate. Local process-level
  tests do not imply a Docker daemon executed on the development executor.

# M3 verification evidence

- **Behavioral RED**: after the synthetic Redis stream was confirmed deleted,
  M2's relay did not recover the already-accepted and previously published
  order. The expected terminal state timed out. [Captured output](m3-recovery-red.txt).
- **Policy RED**: the execution-only scaffold did not retry, open the circuit
  or refresh a failed probe's cooldown; three behavior assertions failed.
  [Captured output](m3-unit-red.txt).
- **GREEN**: **26 unit and 8 PostgreSQL integration tests**, plus **4 standard
  E2E tests**, on Python 3.12.16 with PostgreSQL 17.12 and Redis 8.0.2.
  [Unit/integration output](m3-green-unit-integration.txt) · [E2E output](m3-green-e2e.txt).
- **Seven dedicated resilience tests passed** on a second disposable stack with
  the official Toxiproxy 2.13.0 binary, listening only on fixed loopback ports.
  The tests observed actual latency/timeout/cut and restoration, live circuits
  opening and automatically recovering, process exit before and after the
  commit/ACK boundary, stream-reset recovery, and exclusive relay claims.
  [Captured output](m3-green-resilience.txt).
- Four Compose configurations validated offline. Actual image/container execution
  is gated separately by GitHub Actions. No production service or target was used.

## M3 Compose listener canonicalization follow-up

GitHub CI exposed an equivalent dual-stack rendering for the configured
wildcard on the proxy port. A focused test reproduced the failing IPv6
wildcard spelling. [Captured output](m3-compose-listener-red.txt).
The revised assertion accepts the IPv4 or IPv6 wildcard only on that exact
internal Compose port, retaining the exact Redis upstream and exact native
loopback form. Added two allowed forms and five guard rejection cases. The
full local regression now has 34 unit/integration, four HTTP E2E and 14
resilience-profile cases (seven proxy topology assertions and seven live
resilience cases), all passed. Compose config confirms the network remains
internal and no service publishes any ports in the resilience profile.

# M4 verification evidence

- **Behavioral RED**: unsafe metric taxonomy and raw route labels, and missing
  availability/latency/recovery accounting.
  [Metrics output](m4-metrics-red.txt) · [SLI output](m4-sli-red.txt).
- **Review regression RED**: wrong quantity, undeclared rejection, sparse
  recovery windows and visibility lost before backlog drain.
  [Contract/window output](m4-review-red.txt) · [Drain output](m4-recovery-drain-red.txt).
- **GREEN**: **56 unit, 8 PostgreSQL integration and 5 real HTTP E2E tests**
  on Python 3.12.16 with PostgreSQL 17.12 and Redis 8.0.2.
  [Unit/integration output](m4-green-unit-integration.txt) · [E2E output](m4-green-e2e.txt).
  The earlier **14 resilience-profile tests** also passed on a fresh isolated
  stack, including real Toxiproxy scenarios and listener guard checks.
  [Resilience output](m4-green-resilience.txt).
- **Independent scrape**: a real local Prometheus listened only on loopback,
  reached the running API and read a successful database backlog observation.
  [Scrape result](m4-green-prometheus.txt).
- Static Compose inspection confirms observability uses an internal network
  without published ports. The exact Grafana/Prometheus containers, Docker
  profile and capped CI Locust smoke are release gates in GitHub Actions, not
  inferred from local process tests.
- A shared cloud executor is not a qualified baseline runner. The offline
  recovery tests use declared synthetic input, not a measured post-fault SLA.
