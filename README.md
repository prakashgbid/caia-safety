# caia-safety

> **Alpha — API stability not yet guaranteed.** External contributions welcome after v1.0.0. Until then this repo is developed in the open by the CAIA team only. See [CONTRIBUTING.md](CONTRIBUTING.md).

[![CI](https://github.com/prakashgbid/caia-safety/actions/workflows/ci.yml/badge.svg)](https://github.com/prakashgbid/caia-safety/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)

**Install** (PyPI publish pending; install from tag):

```bash
pip install "caia-safety @ git+https://github.com/prakashgbid/caia-safety@v0.3.0"
```

Kill switch, circuit breaker, and cost-cap safety primitives for autonomous /
agentic CAIA services — the code-first guardrails behind
[`runaway-loop-guard`](https://thivaan.atlassian.net/browse/STOL-6799). The
kill switch halts a service via a durable, Postgres-backed control plane; the
cost cap enforces a rolling USD/hour spend limit; the circuit breaker pauses a
consumer after N consecutive downstream failures. All three fail **safe**:
on any error each primitive prefers "stop" over "keep going unsupervised."

## Background: STOL-6987

The kill switch was originally a file marker (`/tmp/autofactory.paused`) that
lived in each container's own ephemeral filesystem. On container
recreate/rebuild the file silently vanished and the factory un-paused itself
undetected for 18 minutes during a PR rebuild. STOL-6987 replaced it with a
durable HTTP client over `caia-self-healer`'s Postgres-backed
`safety.kill_switch` table (5s Redis-cached server-side, 5s in-process cache
client-side). The legacy file-based `is_paused()` / `killswitch_path()` API
has been removed as of 0.3.0 — use `is_engaged()` / `is_engaged_async()` only.

## Usage

```python
from caia_safety import kill_switch, is_engaged

# module-level singleton, reads CAIA_SAFETY_URL (default http://caia-self-healer:9140)
if kill_switch.is_engaged("autofactory"):
    ...  # pause: do not dispatch new work

# convenience function form, same singleton
if is_engaged("autofactory"):
    ...

# admin write path (ops tooling, not loop consumers)
kill_switch.set_engaged("autofactory", enabled=True, engaged_by="ops", reason="incident")
```

```python
from caia_safety import CostCap

cap = CostCap(cap_usd_per_hour=5.0)
if cap.available(estimated_next_call_usd=0.02):
    # ... make the call ...
    cap.record(0.02)
```

```python
from caia_safety import CircuitBreaker, CircuitState

breaker = CircuitBreaker(failure_threshold=5, reset_seconds=60)
if breaker.is_open():
    ...  # skip the call, breaker tripped
try:
    ...  # do the call
    breaker.record_success()
except Exception:
    breaker.record_failure()
```

## Why fail-safe matters

Every primitive here fails toward **stopping**, not continuing. `KillSwitch`
reports `engaged=True` (paused) on any network error reaching the safety
service — an infra outage pauses the caller instead of silently un-pausing
it, which is the correct default for a runaway-loop guard. This mirrors the
root-cause lesson of STOL-6987: a safety primitive that fails open is worse
than no safety primitive at all.

## Configuration (env vars)

| Var | Default | Purpose |
|---|---|---|
| `CAIA_SAFETY_URL` | `http://caia-self-healer:9140` | Kill-switch service base URL |

## Tests

```bash
pip install -e ".[dev]"
pytest -v
```

10 cases: cost-cap availability/blocking/window-pruning (3), circuit-breaker
open-after-threshold/reset-on-success/half-open-after-reset (3), and
kill-switch engaged-true/engaged-false/fails-safe-on-error/respects-cache-ttl
(4, via `respx`-mocked HTTP) — see `tests/test_safety.py`.
