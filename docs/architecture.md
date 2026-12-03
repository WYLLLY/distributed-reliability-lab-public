# Architecture and milestone boundaries

```mermaid
flowchart LR
    Client["Synthetic HTTP client"] --> API["FastAPI API"]
    API --> DB[("PostgreSQL: orders, inventory, outbox")]
    DB --> Relay["Outbox relay"]
    Relay --> Stream[("Redis Stream")]
    Stream --> Worker["Inventory worker"]
    Worker --> DB
    Worker -->|"ACK after commit"| Stream
```

PostgreSQL is authoritative. The API returns HTTP 202 after the order and
outbox event commit together. The relay publishes a stable event identifier
and then marks it published, so publishing before a database failure can lead
to repeat delivery. The worker serializes processing per order and commits the
reservation (when applicable), terminal state, and processed event together.
It acknowledges the Redis message only after the transaction finishes.

M1 demonstrates the happy-path delivery. M2 adds a unique PostgreSQL claim
for the client/key pair, with a SHA-256 digest of normalized order fields. The
claim, order and outbox row commit together; a deferred foreign key prevents an
orphan claim. A competing insert waits for the winner to commit and reloads the
order in a subsequent statement at explicit READ COMMITTED isolation. Different content for the same key is rejected. The generated fixture credential chooses the principal; public identity
management and general-purpose authentication are outside this lab's scope.

The worker still serializes processing per order and uses one conditional
inventory update. Stock conservation is checked independently by comparing
remaining inventory to summed reservation quantities. Tests force contention
using two actual database backends and observe the locks before releasing a
separate test-held lock. Hypothesis explores the sequential stock model,
not concurrent scheduling.

M3 adds recovery for this synthetic lab. The relay atomically claims no more
than 25 due events with `FOR UPDATE SKIP LOCKED`, advances the due time by one
second and commits before contacting Redis. While an order remains WAITING,
the same durable event can be reissued after that cooldown. A claim lost before
publish or a Redis stream reset therefore does not remove PostgreSQL's ability
to recover the order. The worker recreates a missing consumer group, uses
`XAUTOCLAIM` after 750 ms idle, and acknowledges only after the database
transaction. Delivery remains at least once; reservation remains at most once.

The worker and relay each own a synchronous circuit breaker. Only ordinary
database/Redis connectivity failures are retried: at most three calls with
equal-jitter backoff (100 ms initial ceiling, 300 ms cap), then two exhausted
ticks open the circuit for 1.5 s. One synchronous probe determines whether the
loop closes or reopens the circuit. The tests inject an explicit clock and
deterministic jitter, never relying on arbitrary sleeps to assert policy state.

The official [Toxiproxy image](https://github.com/Shopify/toxiproxy/pkgs/container/toxiproxy)
is digest-pinned and has a single fixed Redis link on an internal network.
Fresh fixture stacks test three controls (latency, timeout and interruption),
then positively verify restoration. A process fixture exercises the two
commit/ACK boundaries; only the synthetic lab stream is reset. M3 does not
claim production failure recovery or bounded history storage. M4 adds
private Prometheus scraping, a provisioned Grafana dashboard and fixed
Locust/client reports. Shared CI verifies only the flow and telemetry, not
reference SLO thresholds. The offline recovery evaluator labels provenance
and cannot infer recovery without independent evidence through backlog drain.

| Gate | Scope |
|---|---|
| M0 | Reviewed architecture and test plan |
| M1 | Live, reproducible foundation and clean-clone tests |
| M2 | Idempotency, stock conservation, duplicate events, deterministic races |
| M3 | Controlled failure injection and recovery |
| M4 | Reproducible load profiles, SLI/SLO and Grafana |
| M5 | Final engineering review, documentation and reproducible reports |

## Failure boundary: database commit, then broker acknowledgement

```mermaid
sequenceDiagram
    participant H as Synthetic HTTP client
    participant A as FastAPI
    participant P as PostgreSQL
    participant R as Outbox relay
    participant S as Redis Streams
    participant W as Inventory worker
    H->>A: Submit synthetic order + fixture identity + key
    A->>P: Commit claim, order and outbox together
    P-->>A: Committed
    A-->>H: HTTP 202 and stable order ID
    R->>P: Claim due event, commit next-due time
    R->>S: Publish durable event ID
    S->>W: Deliver event (at least once)
    W->>P: Commit terminal status, dedupe and optional reservation
    alt Worker exits before ACK
        S->>W: Redeliver or reclaim pending entry
        W->>P: Verify existing processed event; no second reservation
    end
    W->>S: ACK only after the database transaction
    H->>A: Read final order status
    A->>P: Read authoritative state
    A-->>H: Final order result
```

A Redis reset and a worker restart are not equivalent. After Redis state
loss, the relay republishes still-WAITING events from PostgreSQL; after a
worker restart with Redis state intact, the consumer can reclaim abandoned
entries. The tests exercise each mechanism separately. They do not prove
recovery from loss of authoritative PostgreSQL state.
