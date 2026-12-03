# How the lab was built and verified

The Distributed Reliability Lab was delivered as five milestones. An implementation agent owned code and tests; a separate review agent inspected a frozen candidate against the milestone's acceptance criteria. The release step verified source identity and CI before integrating it. These were distinct responsibilities, not a claim of human review or a guarantee that the implementation is defect-free.

## Release loop

1. **Define the boundary.** Start from the last green `main` tree. Define the expected behavior and observable evidence for one milestone. Keep the environment disposable and the workload private.
2. **Demonstrate RED.** Write a behavioral test and check that it fails for the expected reason. A missing dependency, broken runner or failed fixture setup is not evidence that the behavioral test works.
3. **Implement and regress.** Make the test pass, refactor without changing its assertions, then run the relevant suites. Use real PostgreSQL and Redis for the integration and end-to-end gates; use injected clocks and controlled synchronization where a test needs deterministic timing.
4. **Freeze and review.** Record the candidate commit and tree. The independent reviewer checks acceptance criteria and failure cases, not just a green test count. A blocker becomes a focused regression test, a correction and a new review candidate. A previous approval does not cover changed source.
5. **Validate and land.** Run the full GitHub Actions Compose workflow on the pull request. Confirm the submitted tree is the reviewed tree. Land only when the checks pass; then check the resulting tree and the workflow run on `main`. A squash merge can change the commit ID without changing the tree ID. Start the next milestone only after the previous main checkpoint is green.

## Checkpoints

| Milestone | What the checkpoint proved |
|---|---|
| M1 | Repeatable seed/migration and one live API → outbox → Redis → worker → PostgreSQL flow |
| M2 | Idempotent replay, conflicting payload rejection, stock conservation and deterministic database contention |
| M3 | Bounded retries and recovery through broker interruption, stream reset and worker exits around commit/ACK |
| M4 | Internal Prometheus/Grafana telemetry, workload caps, report accounting and recovery evaluation |
| M5 | Clean-clone regression, runbook, and paired JSON/HTML demo reports |

The original milestone reviews and CI runs are retained in the private development history. This source snapshot does not contain those records. The public copy runs the same [verification workflow](../.github/workflows/ci.yml); see the repository’s Actions tab for new runs and report artifacts.

## What review and CI changed

- **M2 — caller identity and target isolation.** Review caught that a caller-provided identity header did not bind the idempotency scope to a principal. The corrected lab uses generated fixture credentials and rejects database connection-routing overrides outside the lab contract. This is lab identity binding, not production authentication.
- **M3 — configuration gate, not a product bug.** The first Compose resilience run reported the fixed listener as IPv6 wildcard syntax instead of IPv4. The correction accepted only the two equivalent wildcard spellings for that exact internal listener, kept upstream and loopback checks strict, and reran the resilience suite. The setup failure was not counted as behavioral RED.
- **M4 — count what was actually promised.** Review required the response quantity to match the request and unexpected business rejections to count as errors. It also prevented an affirmative recovery result when the available observations did not span backlog drain.

## Evidence and limits

The final implementation passed **94 tests from a clean clone**: 75 unit and real-PostgreSQL integration cases, five HTTP end-to-end cases and 14 resilience-profile cases. Local verification also exercised live Prometheus scraping and the bounded Locust smoke. The matching GitHub Actions run exercised the full Compose stack; its artifact pairs raw JSON with HTML containing the raw JSON's SHA-256. That hash identifies the source bytes. It is not a signature and the HTML does not calculate another verdict.

The shared-runner reference-profile experiment is **inconclusive**. Smoke checks and controlled recovery scenarios validate behavior in the disposable lab; they do not prove a production SLA, maximum capacity, or recovery under concurrent load. See the [verification evidence](evidence/README.md) for examples of captured RED/GREEN output and the [runbook](runbook.md) to reproduce the checks.
