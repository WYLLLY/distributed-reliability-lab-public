import os
from uuid import uuid4

import httpx

from reliability_lab.runtime import validate_api_url


def test_keyed_orders_require_generated_synthetic_credential():
    url = validate_api_url(os.environ["LAB_BASE_URL"])
    key = uuid4().hex
    payload = {"sku": "demo-widget", "quantity": 1}
    with httpx.Client(base_url=url, timeout=3, trust_env=False) as client:
        missing = client.post(
            "/orders", json=payload, headers={"Idempotency-Key": key, "X-Lab-Client": "client-a"}
        )
        assert missing.status_code == 401
        assert missing.headers["www-authenticate"] == "Bearer"
        invalid = client.post(
            "/orders", json=payload,
            headers={"Idempotency-Key": key, "Authorization": "Bearer invalid-fixture"},
        )
        assert invalid.status_code == 401
        authenticated = client.post(
            "/orders", json=payload,
            headers={"Idempotency-Key": key, "Authorization": f"Bearer {os.environ['LAB_CLIENT_A_TOKEN']}"},
        )
        assert authenticated.status_code == 202
