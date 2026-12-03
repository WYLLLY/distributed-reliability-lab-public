import os
from uuid import uuid4

import httpx

from reliability_lab.runtime import validate_api_url


def test_live_metrics_are_scrapable_and_never_export_raw_ids():
    base_url = validate_api_url(os.environ["LAB_BASE_URL"])
    missing = uuid4()
    with httpx.Client(base_url=base_url, timeout=3, trust_env=False) as client:
        assert client.get(f"/orders/{missing}").status_code == 404
        assert client.get(f"/missing/{missing}").status_code == 404
        response = client.get("/metrics")
        assert response.status_code == 200
        assert "text/plain" in response.headers["content-type"]
        output = response.text
        assert str(missing) not in output
        assert 'lab_http_requests_total{method="GET",outcome="client_error",route="order"}' in output
        assert 'lab_http_requests_total{method="GET",outcome="client_error",route="other"}' in output
        assert "lab_backlog_sample_success 1.0" in output
        assert 'le="0.3"' in output
