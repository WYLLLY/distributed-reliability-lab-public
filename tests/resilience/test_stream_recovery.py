import os
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import pytest

from reliability_lab.repository import Repository
from reliability_lab.runtime import Settings
from reliability_lab.transport import GROUP, STREAM, Stream, consume_once, relay_once


@pytest.fixture(autouse=True)
def require_disposable_stack():
    assert os.environ.get("LAB_RESILIENCE_MODE") == "isolated"
    assert Settings.from_env().redis_url in {
        "redis://redis-proxy:16379/0", "redis://127.0.0.1:26373/0",
    }


def eventually(predicate, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("lab recovery condition was not reached within its deadline")


def test_lost_stream_does_not_strand_accepted_order():
    config = Settings.from_env()
    repo = Repository(config.database_url)
    stream = Stream(config.redis_url)
    order = repo.create(f"lab-reset-{uuid4().hex}", 1)
    event = repo.get_event(order.id)
    stream.ensure_group()
    relay_once(repo, stream)
    assert any(fields["event_id"] == str(event.id) for _, fields in stream.client.xrange(STREAM))
    try:
        # The test profile owns this one synthetic stream and no other keys.
        assert stream.client.delete(STREAM) == 1
        assert stream.client.exists(STREAM) == 0
        assert repo.get(order.id).state == "WAITING"

        reissued = set()

        def recovered():
            stream.ensure_group()
            relay_once(repo, stream)
            reissued.update(fields["event_id"] for _, fields in stream.client.xrange(STREAM))
            consume_once(repo, stream, "test-recovered-worker")
            return repo.get(order.id).state == "REJECTED"

        eventually(recovered, timeout=3)
        seen = stream.client.xrange(STREAM)
        assert str(event.id) in reissued
        assert not any(fields["event_id"] == str(event.id) for _, fields in seen)
        assert stream.client.xpending(STREAM, GROUP)["pending"] == 0
    finally:
        stream.ensure_group()


@pytest.mark.parametrize("phase", ["before-commit", "after-commit"])
def test_worker_exit_at_a_commit_boundary_recovers_once(phase):
    config = Settings.from_env()
    repo = Repository(config.database_url)
    stream = Stream(config.redis_url)
    sku = f"lab-restart-{uuid4().hex}"
    with repo.connection() as conn:
        conn.execute(
            "INSERT INTO inventory(sku, initial, available) VALUES (%s, 1, 1)", (sku,)
        )
    order = repo.create(sku, 1)
    event = repo.get_event(order.id)
    stream.ensure_group()
    relay_once(repo, stream)
    try:
        # Child serves this fixed fixture and exits without ACK:
        # a second consumer must reclaim the actual pending delivery.
        probe = Path(__file__).with_name("worker_probe.py")
        completed = subprocess.run(
            [sys.executable, str(probe), phase, str(event.id)], check=False,
            capture_output=True, timeout=5,
        )
        assert completed.returncode == 0, completed.stderr.decode()
        assert stream.client.xpending(STREAM, GROUP)["pending"] == 1
        assert repo.get(order.id).state == (
            "WAITING" if phase == "before-commit" else "RESERVED"
        )

        def recovered():
            consume_once(repo, stream, f"replacement-{phase}")
            return (
                repo.get(order.id).state == "RESERVED"
                and stream.client.xpending(STREAM, GROUP)["pending"] == 0
            )

        eventually(recovered, timeout=5)
        with repo.connection() as conn:
            assert conn.execute(
                "SELECT available FROM inventory WHERE sku = %s", (sku,)
            ).fetchone() == {"available": 0}
            assert conn.execute(
                "SELECT count(*) FROM reservations WHERE order_id = %s", (order.id,)
            ).fetchone() == {"count": 1}
            assert conn.execute(
                "SELECT count(*) FROM processed_events WHERE event_id = %s", (event.id,)
            ).fetchone() == {"count": 1}
    finally:
        stream.ensure_group()
