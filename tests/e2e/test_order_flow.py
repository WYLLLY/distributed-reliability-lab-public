import os
import time

import httpx

from reliability_lab.runtime import validate_api_url


def test_order_traverses_real_http_db_redis_worker_and_reaches_terminal_state():
    base_url = validate_api_url(os.environ["LAB_BASE_URL"])
    with httpx.Client(base_url=base_url, timeout=3, trust_env=False, follow_redirects=False) as client:
        assert client.get("/ready").json() == {"status": "ready"}
        accepted = client.post("/orders", json={"sku": "demo-widget", "quantity": 1})
        assert accepted.status_code == 202
        order_id = accepted.json()["id"]
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            response = client.get(f"/orders/{order_id}")
            assert response.status_code == 200
            if response.json()["state"] != "WAITING":
                assert response.json() == {
                    "id": order_id, "sku": "demo-widget",
                    "quantity": 1, "state": "RESERVED"
                }
                return
            time.sleep(0.1)
        raise AssertionError("real worker did not finish the order before the deadline")
