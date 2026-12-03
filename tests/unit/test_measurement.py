import pytest

from reliability_lab.measurement import Observation, baseline_result, recovery_result, summarize


def observation(at=61, latency=0.1, outcome="success"):
    return Observation(at, latency, outcome)


def test_error_and_latency_denominators_include_attempts_that_timed_out():
    result = summarize([
        observation(), observation(latency=0.20, outcome="expected_business"),
        observation(latency=0.5), observation(latency=1, outcome="timeout"),
        observation(outcome="rate_limited"), observation(outcome="server_error"),
    ])
    assert result["available_fraction"] == pytest.approx(3 / 6)
    assert result["timely_fraction"] == pytest.approx(2 / 6)
    assert result["outcomes"]["timeout"] == 1
    assert result["p95_seconds"] == 1


def test_baseline_requires_fixed_window_sample_and_qualified_runner():
    samples = [observation(at=59)] * 300 + [observation(at=61)] * 999 + [observation(at=360)] * 10
    insufficient = baseline_result(samples, qualified_runner=True)
    assert insufficient["status"] == "inconclusive"
    assert insufficient["samples"] == 999
    samples.append(observation(at=61))
    assert baseline_result(samples, qualified_runner=False)["status"] == "inconclusive"
    assert baseline_result(samples, qualified_runner=True)["status"] == "pass"


def test_baseline_fails_when_slow_or_erroneous_even_with_enough_samples():
    samples = [observation()] * 989 + [observation(outcome="unexpected")] * 11
    assert baseline_result(samples, qualified_runner=True)["status"] == "fail"


def test_recovery_requires_two_successful_windows_and_backlog_drain_inside_sixty_seconds():
    samples = [observation(at=101.0 + 0.08*i) for i in range(100)]
    samples += [observation(at=111.0 + 0.08*i) for i in range(100)]
    ok = recovery_result(samples, restored_at=100, drained_at=117, invariants_intact=True)
    assert ok == {"status": "pass", "recovered_in_seconds": 20.0}
    assert recovery_result(samples, restored_at=None, drained_at=117, invariants_intact=True)["status"] == "inconclusive"
    assert recovery_result(samples, restored_at=100, drained_at=161, invariants_intact=True)["status"] == "fail"
    assert recovery_result(samples, restored_at=100, drained_at=117, invariants_intact=False)["status"] == "fail"
    assert recovery_result(samples[:99], restored_at=100, drained_at=117, invariants_intact=True)["status"] == "inconclusive"


def test_recovery_does_not_ignore_intervening_failed_window():
    windows = []
    for offset, outcome in ((0, "success"), (10, "timeout"), (20, "success")):
        windows.extend(observation(at=101 + offset + i*0.08, outcome=outcome) for i in range(100))
    assert recovery_result(windows, restored_at=100, drained_at=102, invariants_intact=True)["status"] == "fail"


def test_recovery_is_inconclusive_for_nonadjacent_eligible_windows():
    samples = [observation(at=101.0 + 0.08*i) for i in range(100)]
    samples += [observation(at=121.0 + 0.08*i) for i in range(100)]
    assert recovery_result(samples, restored_at=100, drained_at=117, invariants_intact=True)["status"] == "inconclusive"


def test_recovery_requires_visibility_through_backlog_drain():
    early = [observation(at=101.0 + 0.08*i) for i in range(100)]
    early += [observation(at=111.0 + 0.08*i) for i in range(100)]
    assert recovery_result(early, restored_at=100, drained_at=140, invariants_intact=True)["status"] == "inconclusive"
    late = [observation(at=131.0 + 0.08*i) for i in range(100)]
    late += [observation(at=141.0 + 0.08*i, outcome="timeout") for i in range(100)]
    assert recovery_result(early+late, restored_at=100, drained_at=140, invariants_intact=True)["status"] == "fail"


def test_offline_report_keeps_synthetic_provenance_without_claiming_recovery():
    from reliability_lab.recovery_report import evaluate_recovery

    result = evaluate_recovery({
        "source": "synthetic", "invariants_intact": True,
        "restored_at": None, "drained_at": None, "observations": [],
    })
    assert result["source_declared_by_caller"] == "synthetic"
    assert result["production_sla"] is False
    assert result["sample_count"] == 0
    assert result["result"]["status"] == "inconclusive"
