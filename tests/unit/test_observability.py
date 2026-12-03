import pytest

from reliability_lab.observability import route_label, status_outcome


@pytest.mark.parametrize(
    ("status", "outcome"),
    [(202, "served"), (400, "client_error"), (409, "conflict"), (429, "rate_limited"),
     (500, "server_error"), (503, "server_error")],
)
def test_status_classification_distinguishes_throttling_and_errors(status, outcome):
    assert status_outcome(status) == outcome


def test_route_labels_never_contain_ids_or_unknown_paths():
    assert route_label("/orders") == "orders"
    assert route_label("/orders/{order_id}") == "order"
    assert route_label("/orders/a-real-id") == "other"
    assert route_label("/unexpected/customer-record") == "other"


def test_metrics_render_fixed_names_and_retain_last_backlog_when_source_fails():
    from reliability_lab.observability import HttpMetrics

    metrics = HttpMetrics()
    metrics.observe("/orders/customer-58", "IMPOSSIBLE", 429, 0.4)
    metrics.update_backlog((3, 5))
    metrics.update_backlog(None)
    output = metrics.render().decode()
    assert "customer-58" not in output and "IMPOSSIBLE" not in output
    assert 'lab_http_requests_total{method="other",outcome="rate_limited",route="other"} 1.0' in output
    assert "lab_waiting_orders 3.0" in output
    assert "lab_oldest_waiting_seconds 5.0" in output
    assert "lab_backlog_sample_success 0.0" in output


def test_process_metrics_track_retry_and_all_breaker_states():
    from reliability_lab.observability import ProcessMetrics
    from reliability_lab.resilience import CircuitBreaker, RetryPolicy
    from prometheus_client import generate_latest

    class Transient(Exception):
        pass

    timer = [0.0]
    metrics = ProcessMetrics("worker")
    breaker = CircuitBreaker(
        failure_threshold=1, cooldown=1, clock=lambda: timer[0],
        on_state=metrics.state_changed,
    )

    def broken():
        raise Transient

    retry = RetryPolicy(attempts=2)
    with pytest.raises(Transient):
        breaker.run(lambda: retry.run(
            broken, (Transient,), sleep=lambda _: None, random=lambda: 0.5,
            on_retry=metrics.retry_scheduled,
        ), (Transient,))
    timer[0] = 1.0
    assert breaker.run(lambda: True, (Transient,))
    exposition = generate_latest(metrics.registry).decode()
    assert 'lab_dependency_retries_total{component="worker"} 1.0' in exposition
    for value in ("OPEN", "HALF_OPEN", "CLOSED"):
        assert f'lab_circuit_transitions_total{{component="worker",state="{value}"}} 1.0' in exposition
    assert 'lab_circuit_state{component="worker"} 0.0' in exposition
