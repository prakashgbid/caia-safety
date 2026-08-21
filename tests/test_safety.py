import os
import time
import pytest

from caia_safety import CostCap, CircuitBreaker


def test_cost_cap_available_when_empty():
    c = CostCap(1.0)
    assert c.available(0.5) is True


def test_cost_cap_blocks_over_budget():
    c = CostCap(1.0)
    c.record(0.9)
    assert c.available(0.5) is False


def test_cost_cap_prunes_old_entries():
    c = CostCap(1.0, window_seconds=1)
    c.record(0.9)
    time.sleep(1.1)
    assert c.spent() == 0.0


def test_circuit_breaker_opens_after_threshold():
    b = CircuitBreaker(failure_threshold=3, reset_seconds=60)
    for _ in range(3):
        b.record_failure()
    assert b.is_open() is True


def test_circuit_breaker_resets_on_success():
    b = CircuitBreaker(failure_threshold=2, reset_seconds=60)
    b.record_failure()
    b.record_success()
    b.record_failure()
    assert b.is_open() is False


def test_circuit_breaker_half_open_after_reset():
    b = CircuitBreaker(failure_threshold=1, reset_seconds=1)
    b.record_failure()
    assert b.is_open() is True
    time.sleep(1.1)
    from caia_safety import CircuitState
    assert b.state == CircuitState.HALF_OPEN


# --- STOL-6987: durable Postgres-backed KillSwitch (HTTP client) tests ---

import respx
from httpx import Response
from caia_safety import KillSwitch


@respx.mock
def test_killswitch_engaged_true():
    respx.get("http://safety.test/safety/kill-switch/autofactory").mock(
        return_value=Response(200, json={"name": "autofactory", "enabled": True}))
    ks = KillSwitch(base_url="http://safety.test", cache_ttl=0)
    assert ks.is_engaged("autofactory") is True


@respx.mock
def test_killswitch_engaged_false():
    respx.get("http://safety.test/safety/kill-switch/autofactory").mock(
        return_value=Response(200, json={"name": "autofactory", "enabled": False}))
    ks = KillSwitch(base_url="http://safety.test", cache_ttl=0)
    assert ks.is_engaged("autofactory") is False


@respx.mock
def test_killswitch_fails_safe_on_error():
    respx.get("http://safety.test/safety/kill-switch/autofactory").mock(
        side_effect=Exception("boom"))
    ks = KillSwitch(base_url="http://safety.test", cache_ttl=0)
    assert ks.is_engaged("autofactory") is True  # fail-safe = paused


@respx.mock
def test_killswitch_respects_cache_ttl():
    route = respx.get("http://safety.test/safety/kill-switch/autofactory").mock(
        return_value=Response(200, json={"name": "autofactory", "enabled": False}))
    ks = KillSwitch(base_url="http://safety.test", cache_ttl=30)
    ks.is_engaged("autofactory")
    ks.is_engaged("autofactory")
    assert route.call_count == 1
