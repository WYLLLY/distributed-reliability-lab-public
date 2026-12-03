import os
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import httpx
import pytest

from reliability_lab.repository import Repository
from reliability_lab.runtime import validate_api_url


@pytest.mark.parametrize("second_quantity", [1, 2], ids=["same-payload", "conflicting-payload"])
def test_concurrent_idempotency_requests_create_one_order(second_quantity):
    base_url = validate_api_url(os.environ["LAB_BASE_URL"])
    repo = Repository(os.environ["DATABASE_URL"])
    key = uuid4().hex
    sku = f"race-{key}"
    headers = {"Authorization": f"Bearer {os.environ['LAB_CLIENT_A_TOKEN']}", "Idempotency-Key": key}
    payload = {"sku": sku, "quantity": 1}
    barrier = Barrier(3, timeout=5)

    def send(quantity):
        with httpx.Client(base_url=base_url, timeout=8, trust_env=False) as client:
            barrier.wait()
            return client.post("/orders", json={**payload, "quantity": quantity}, headers=headers)

    with ThreadPoolExecutor(2) as pool:
        # Keep at least one request in the database long enough to prove
        # both SQL backends are genuinely contending, not just both queued.
        with repo.connection() as lock:
            lock.execute("LOCK TABLE orders IN SHARE MODE")
            first, second = pool.submit(send, 1), pool.submit(send, second_quantity)
            barrier.wait()
            deadline = time.monotonic() + 5
            with repo.connection(autocommit=True) as inspect:
                while time.monotonic() < deadline:
                    blocked = inspect.execute(
                        "SELECT count(DISTINCT pid) FROM pg_stat_activity "
                        "WHERE datname = current_database() AND wait_event_type = 'Lock' "
                        "AND (query LIKE 'INSERT INTO orders %' OR "
                        "query LIKE 'INSERT INTO idempotency_keys%')"
                    ).fetchone()["count"]
                    if blocked >= 2:
                        break
                    time.sleep(0.01)
                else:
                    raise AssertionError("both HTTP requests did not contend on PostgreSQL")
        responses = [first.result(timeout=8), second.result(timeout=8)]

    accepted = [r for r in responses if r.status_code == 202]
    if second_quantity == 1:
        assert len(accepted) == 2, [(r.status_code, r.text) for r in responses]
        assert accepted[0].json()["id"] == accepted[1].json()["id"]
    else:
        assert sorted(r.status_code for r in responses) == [202, 409]
    winner = accepted[0].json()
    with httpx.Client(base_url=base_url, timeout=3, trust_env=False) as client:
        conflict = client.post(
            "/orders", json={**payload, "quantity": 3}, headers=headers
        )
        assert conflict.status_code == 409
        replay = client.post(
            "/orders", json={**payload, "quantity": winner["quantity"]}, headers=headers
        )
        assert replay.status_code == 202
        assert replay.json()["id"] == winner["id"]
        other = client.post(
            "/orders", json=payload, headers={**headers, "Authorization": f"Bearer {os.environ['LAB_CLIENT_B_TOKEN']}"}
        )
        assert other.status_code == 202
        assert other.json()["id"] != winner["id"]
    with repo.connection() as connection:
        assert connection.execute(
            "SELECT count(*) FROM orders WHERE sku = %s", (sku,)
        ).fetchone() == {"count": 2}
        assert connection.execute(
            "SELECT count(*) FROM orders o JOIN outbox x ON x.order_id = o.id WHERE o.sku = %s",
            (sku,),
        ).fetchone() == {"count": 2}
        assert connection.execute(
            "SELECT count(*) FROM idempotency_keys WHERE key = %s", (key,)
        ).fetchone() == {"count": 2}
