import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4



from reliability_lab.repository import Repository
from reliability_lab.runtime import Settings
from reliability_lab.transport import GROUP, STREAM, Stream, consume_once, relay_once


def test_relay_claim_is_exclusive_and_waiting_event_remains_durable():
    assert os.environ.get("LAB_RESILIENCE_MODE") == "isolated"
    config = Settings.from_env()
    assert config.redis_url in {"redis://redis-proxy:16379/0", "redis://127.0.0.1:26373/0"}
    repo = Repository(config.database_url)
    stream = Stream(config.redis_url)
    order = repo.create(f"lab-claim-{uuid4().hex}", 1)
    event = repo.get_event(order.id)
    barrier = Barrier(2, timeout=4)

    def claim():
        barrier.wait()
        return [row.id for row in repo.claim_republication(cooldown_seconds=30)]

    with ThreadPoolExecutor(2) as pool:
        first, second = pool.submit(claim), pool.submit(claim)
        observed = [first.result(timeout=5), second.result(timeout=5)]
    assert sum(identities.count(event.id) for identities in observed) == 1
    assert repo.get(order.id).state == "WAITING"

    # Explicitly expire the lab fixture's claim, avoiding a long sleep and not
    # simulating a change to any other order.
    with repo.connection() as conn:
        conn.execute(
            "UPDATE outbox SET next_publish_at = now() WHERE id = %s", (event.id,)
        )
    stream.ensure_group()
    relay_once(repo, stream)
    consume_once(repo, stream, "test-recovered-claim")
    assert repo.get(order.id).state == "REJECTED"
    assert stream.client.xpending(STREAM, GROUP)["pending"] == 0
