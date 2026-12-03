import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from uuid import uuid4

import httpx
import pytest
from redis.exceptions import ConnectionError, TimeoutError

from reliability_lab.repository import Repository
from reliability_lab.runtime import Settings, validate_api_url
from reliability_lab.transport import GROUP, STREAM, Stream

# Exact pairs only; only the internally configured Redis proxy can be altered.
TOPOLOGIES = {
    "http://redis-proxy:8474": (
        "redis://redis-proxy:16379/0", frozenset({"0.0.0.0:16379", "[::]:16379"}), "redis:6379",
    ),
    "http://127.0.0.1:28474": (
        "redis://127.0.0.1:26373/0", frozenset({"127.0.0.1:26373"}), "127.0.0.1:26372",
    ),
}


def assert_expected_routes(control_url, state):
    _, expected_listeners, expected_upstream = TOPOLOGIES[control_url]
    # Go may canonicalize an IPv4 wildcard to a dual-stack wildcard. The
    # allowance applies only to the same fixed port on the internal network.
    assert state["listen"] in expected_listeners
    assert state["upstream"] == expected_upstream


@pytest.mark.parametrize("listener", ["0.0.0.0:16379", "[::]:16379"])
def test_accepts_only_the_fixed_compose_wildcard_aliases(listener):
    assert_expected_routes(
        "http://redis-proxy:8474", {"listen": listener, "upstream": "redis:6379"},
    )


@pytest.mark.parametrize(
    ("control", "listener", "upstream"),
    [
        ("http://redis-proxy:8474", "[::]:16380", "redis:6379"),
        ("http://redis-proxy:8474", "127.0.0.1:16379", "redis:6379"),
        ("http://redis-proxy:8474", "0.0.0.0:16379", "other:6379"),
        ("http://127.0.0.1:28474", "[::]:26373", "127.0.0.1:26372"),
        ("http://127.0.0.1:28474", "127.0.0.1:26373", "127.0.0.1:26371"),
    ],
)
def test_preserves_port_upstream_and_loopback_guards(control, listener, upstream):
    with pytest.raises(AssertionError):
        assert_expected_routes(control, {"listen": listener, "upstream": upstream})


def eventually(predicate, timeout=6):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("bounded lab recovery condition was not met")


@pytest.fixture
def isolated_proxy():
    assert os.environ.get("LAB_RESILIENCE_MODE") == "isolated"
    control_url = os.environ["LAB_TOXIPROXY_URL"]
    stream_url, _, _ = TOPOLOGIES[control_url]
    assert Settings.from_env().redis_url == stream_url
    with httpx.Client(base_url=control_url, timeout=2, trust_env=False) as client:
        response = client.get("/proxies/lab-redis")
        response.raise_for_status()
        state = response.json()
        assert_expected_routes(control_url, state)
        assert state["enabled"]
        yield client, Stream(stream_url)


@contextmanager
def disconnected(client):
    try:
        response = client.post("/proxies/lab-redis", json={"enabled": False})
        response.raise_for_status()
        assert response.json()["enabled"] is False
        yield
    finally:
        response = client.post("/proxies/lab-redis", json={"enabled": True})
        response.raise_for_status()
        assert response.json()["enabled"] is True


@contextmanager
def apply_fixed_latency(client):
    name = "lab-downstream-latency"
    try:
        response = client.post(
            "/proxies/lab-redis/toxics",
            json={
                "name": name, "type": "latency", "stream": "downstream", "toxicity": 1,
                "attributes": {"latency": 150, "jitter": 0},
            },
        )
        response.raise_for_status()
        assert response.json()["attributes"]["latency"] == 150
        yield
    finally:
        response = client.delete(f"/proxies/lab-redis/toxics/{name}")
        assert response.status_code in {204, 404}
        assert not any(
            item["name"] == name
            for item in client.get("/proxies/lab-redis/toxics").raise_for_status().json()
        )


@contextmanager
def managed_component(component):
    assert component in {"relay", "worker"}
    with tempfile.TemporaryFile() as logs:
        process = subprocess.Popen(
            [sys.executable, "-m", "reliability_lab.cli", component],
            stdout=logs, stderr=logs,
        )
        try:
            def opened():
                assert process.poll() is None
                return b"circuit open" in os.pread(logs.fileno(), 8192, 0)
            yield opened
        finally:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)


def test_durable_acceptance_and_recovery_through_fixed_redis_link(isolated_proxy):
    control, stream = isolated_proxy
    repo = Repository(Settings.from_env().database_url)
    sku = f"lab-proxy-{uuid4().hex}"
    with repo.connection() as connection:
        connection.execute(
            "INSERT INTO inventory(sku, initial, available) VALUES (%s, 1, 1)", (sku,)
        )
    base_url = validate_api_url(os.environ["LAB_BASE_URL"])
    with (
        httpx.Client(base_url=base_url, timeout=3, trust_env=False) as client,
        managed_component("relay") as relay_opened,
        managed_component("worker") as worker_opened,
    ):
        assert client.get("/ready").status_code == 200
        with disconnected(control):
            with pytest.raises(ConnectionError):
                stream.ready()
            assert client.get("/ready").status_code == 503
            accepted = client.post("/orders", json={"sku": sku, "quantity": 1})
            assert accepted.status_code == 202
            order = accepted.json()
            assert order["state"] == "WAITING"
            eventually(lambda: relay_opened() and worker_opened())
        assert stream.ready()
        assert client.get("/ready").status_code == 200
        eventually(lambda: client.get(f"/orders/{order['id']}").json()["state"] == "RESERVED")
        eventually(lambda: stream.client.xpending(STREAM, GROUP)["pending"] == 0)
        with repo.connection() as conn:
            assert conn.execute(
                "SELECT count(*) FROM reservations WHERE order_id = %s", (order["id"],)
            ).fetchone() == {"count": 1}


def test_fixed_latency_is_observed_and_cleaned_up(isolated_proxy):
    control, stream = isolated_proxy
    assert stream.ready()
    with apply_fixed_latency(control):
        started = time.monotonic()
        assert stream.ready()
        assert time.monotonic() - started >= 0.10
    assert stream.ready()

def test_fixed_timeout_is_observed_and_cleaned_up(isolated_proxy):
    control, stream = isolated_proxy
    name = "lab-downstream-timeout"
    assert stream.ready()
    try:
        response = control.post(
            "/proxies/lab-redis/toxics",
            json={
                "name": name, "type": "timeout", "stream": "downstream", "toxicity": 1,
                "attributes": {"timeout": 80},
            },
        )
        response.raise_for_status()
        assert response.json()["attributes"]["timeout"] == 80
        with pytest.raises((ConnectionError, TimeoutError)):
            stream.ready()
    finally:
        response = control.delete(f"/proxies/lab-redis/toxics/{name}")
        assert response.status_code in {204, 404}
        assert not any(
            item["name"] == name
            for item in control.get("/proxies/lab-redis/toxics").raise_for_status().json()
        )
    assert stream.ready()
