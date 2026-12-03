import pytest

from reliability_lab.measurement import BASELINE, SMOKE, STRESS, STRESS_LEVELS
from reliability_lab.performance_contract import unexpected_http_outcome, verify_target


def test_profiles_have_fixed_concurrency_duration_and_rate_caps():
    assert (BASELINE.users, BASELINE.think_seconds, BASELINE.rate_cap) == (20, 0.2, 100)
    assert (BASELINE.warmup_seconds, BASELINE.measure_seconds, BASELINE.min_samples) == (60, 300, 1000)
    assert SMOKE.users < BASELINE.users and SMOKE.measure_seconds == 4
    assert sum(seconds for _, seconds in STRESS_LEVELS) == STRESS.measure_seconds
    assert max(users for users, _ in STRESS_LEVELS) <= BASELINE.users


@pytest.mark.parametrize(
    ("target", "mode"),
    [
        ("http://api:8000", None),
        ("https://example.invalid", "isolated"),
        ("http://api:8001", "isolated"),
        ("http://127.0.0.1:28073", "isolated"),
        ("http://127.0.0.1:28072/custom", "isolated"),
    ],
)
def test_performance_target_fails_before_network(target, mode):
    with pytest.raises(ValueError, match="fixed disposable"):
        verify_target(target, mode)


@pytest.mark.parametrize(
    ("status", "timed_out", "outcome"),
    [(0, True, "timeout"), (0, False, "transport_error"), (429, False, "rate_limited"),
     (503, False, "server_error"), (409, False, "unexpected"), (202, False, None)],
)
def test_workload_http_failure_accounting(status, timed_out, outcome):
    assert unexpected_http_outcome(status, 202, timed_out=timed_out) == outcome


def test_order_contract_requires_exact_quantity_and_predeclared_rejection():
    from reliability_lab.performance_contract import evaluate_order

    order_id = "00000000-0000-0000-0000-000000000001"
    body = {"id": order_id, "sku": "demo-widget", "state": "WAITING", "quantity": 1}
    assert evaluate_order(body, order_id, 1) == ("success", order_id)
    assert evaluate_order(body, order_id, 2) == ("unexpected", None)
    rejected = {**body, "state": "REJECTED"}
    assert evaluate_order(rejected, order_id, 1) == ("unexpected", None)
    assert evaluate_order(rejected, order_id, 1, expected_rejection=True) == (
        "expected_business", order_id,
    )
