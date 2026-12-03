import pytest

from reliability_lab.resilience import CircuitBreaker, CircuitOpen, RetryPolicy


class DependencyUnavailable(OSError):
    pass


def test_retries_with_bounded_deterministic_jitter_and_stops_on_budget():
    calls, delays = [], []

    def unfortunate():
        calls.append(True)
        raise DependencyUnavailable

    with pytest.raises(DependencyUnavailable):
        RetryPolicy(attempts=4, base_delay=0.1, max_delay=0.2).run(
            unfortunate, (DependencyUnavailable,), sleep=delays.append, random=lambda: 0.5
        )
    assert len(calls) == 4
    assert delays == pytest.approx([0.075, 0.15, 0.15])


def test_nontransient_errors_are_never_retried():
    delays = []
    with pytest.raises(ValueError):
        RetryPolicy().run(
            lambda: int("not-an-int"), (DependencyUnavailable,),
            sleep=delays.append, random=lambda: 0.5,
        )
    assert delays == []


def test_breaker_opens_then_probes_and_closes_using_injected_clock():
    now, calls = [10.0], []

    def unavailable():
        calls.append(True)
        raise DependencyUnavailable

    breaker = CircuitBreaker(failure_threshold=2, cooldown=1.5, clock=lambda: now[0])
    for _ in range(2):
        with pytest.raises(DependencyUnavailable):
            breaker.run(unavailable, (DependencyUnavailable,))
    assert breaker.state == "OPEN"
    with pytest.raises(CircuitOpen, match="temporarily open") as opened:
        breaker.run(lambda: True, (DependencyUnavailable,))
    assert opened.value.retry_after == pytest.approx(1.5)
    assert len(calls) == 2

    def recovered():
        assert breaker.state == "HALF_OPEN"
        return "healthy"

    now[0] += 1.5
    assert breaker.run(recovered, (DependencyUnavailable,)) == "healthy"
    assert breaker.state == "CLOSED"


def test_failed_probe_reopens_with_a_fresh_cooldown():
    now = [0.0]
    breaker = CircuitBreaker(failure_threshold=1, cooldown=1.5, clock=lambda: now[0])

    def unavailable():
        raise DependencyUnavailable

    with pytest.raises(DependencyUnavailable):
        breaker.run(unavailable, (DependencyUnavailable,))
    now[0] = 1.5
    with pytest.raises(DependencyUnavailable):
        breaker.run(unavailable, (DependencyUnavailable,))
    with pytest.raises(CircuitOpen) as opened:
        breaker.run(lambda: True, (DependencyUnavailable,))
    assert opened.value.retry_after == pytest.approx(1.5)
