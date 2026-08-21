"""caia-safety: kill-switch + LLM cost-cap + circuit-breaker helpers.

Extracted from patterns in 5+ CAIA apps. Enforces factory-v2-policies
(kill-switch, cost cap, circuit breaker) as reusable code, not config.

STOL-6987 (2026-08-21): kill-switch upgraded from a file marker (wiped on
container recreate) to a durable HTTP client over caia-self-healer's
Postgres-backed `safety.kill_switch` table. The legacy file-based
`is_paused`/`killswitch_path` API has been removed — use
`kill_switch.is_engaged(...)` / `is_engaged_async(...)` only.
"""
from .killswitch import (
    KillSwitch,
    kill_switch,
    is_engaged,
    is_engaged_async,
)
from .cost_cap import CostCap
from .circuit_breaker import CircuitBreaker, CircuitState

__all__ = [
    "KillSwitch", "kill_switch", "is_engaged", "is_engaged_async",
    "CostCap", "CircuitBreaker", "CircuitState",
]
__version__ = "0.3.0"
