"""Kill-switch: durable, Postgres-backed, Redis-cached (STOL-6987).

Root cause of STOL-6987: the legacy file-based switch
(`/tmp/autofactory.paused`) lived in each container's own ephemeral
filesystem (no host bind-mount on caia-orchestrator / caia-jira-bridge).
On container recreate/rebuild the file vanished and the factory silently
un-paused (observed: 18 min undetected during the PR #15 rebuild).

New design: caia-self-healer hosts the single source of truth
(Postgres table `safety.kill_switch`, 5s Redis cache) behind
GET/POST /safety/kill-switch/{name}. Every consumer becomes a thin HTTP
client with a short in-process cache. On ANY failure to reach the safety
service (network error, timeout, 5xx) the client fails SAFE — i.e. it
reports the switch as ENGAGED (paused) rather than silently open. This
means an infra outage pauses the factory instead of un-pausing it, which
is the correct default for a runaway-loop guard.

STOL-6987 kill-switch unification (2026-08-21): the legacy file-based API
(`is_paused` / `killswitch_path`) has been REMOVED. Every consumer now goes
through `KillSwitch.is_engaged()` / `is_engaged_async()` only — the file
fallback that caused an 18-minute silent unpause during PR #15's rebuild
must never come back. See [[runaway-loop-guard]].
"""
from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field

import httpx

log = logging.getLogger("caia_safety.killswitch")

_DEFAULT_SAFETY_URL = "http://caia-self-healer:9140"
_DEFAULT_CACHE_TTL = 5.0
_DEFAULT_TIMEOUT = 3.0


# --- durable, DB-backed API (single source of truth) -----------------------

@dataclass
class KillSwitch:
    """Thin HTTP client over caia-self-healer's durable kill-switch service.

    One instance is safe to share process-wide; it keeps a tiny in-process
    cache (default 5s) on top of the service's own Redis cache so a busy
    loop doesn't fire an HTTP call on every tick.
    """

    base_url: str = field(default_factory=lambda: os.environ.get(
        "CAIA_SAFETY_URL", _DEFAULT_SAFETY_URL))
    cache_ttl: float = _DEFAULT_CACHE_TTL
    timeout: float = _DEFAULT_TIMEOUT
    fail_safe_engaged: bool = True  # on error, report "engaged" (paused) not "clear"

    def __post_init__(self) -> None:
        self._cache: dict[str, tuple[float, bool]] = {}

    def _cached(self, name: str) -> bool | None:
        hit = self._cache.get(name)
        if hit is None:
            return None
        ts, val = hit
        if (time.monotonic() - ts) > self.cache_ttl:
            return None
        return val

    def _store(self, name: str, val: bool) -> None:
        self._cache[name] = (time.monotonic(), val)

    def is_engaged(self, name: str = "autofactory") -> bool:
        """Sync check. Safe to call from sync code paths (e.g. APScheduler jobs)."""
        cached = self._cached(name)
        if cached is not None:
            return cached
        try:
            r = httpx.get(f"{self.base_url}/safety/kill-switch/{name}", timeout=self.timeout)
            r.raise_for_status()
            engaged = bool(r.json()["enabled"])
            self._store(name, engaged)
            return engaged
        except Exception as e:  # noqa: BLE001
            log.error("kill-switch check failed for %s: %s - failing SAFE (engaged=%s)",
                      name, e, self.fail_safe_engaged)
            return self.fail_safe_engaged

    async def is_engaged_async(self, name: str = "autofactory") -> bool:
        cached = self._cached(name)
        if cached is not None:
            return cached
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                r = await client.get(f"{self.base_url}/safety/kill-switch/{name}")
                r.raise_for_status()
                engaged = bool(r.json()["enabled"])
                self._store(name, engaged)
                return engaged
        except Exception as e:  # noqa: BLE001
            log.error("kill-switch async check failed for %s: %s - failing SAFE (engaged=%s)",
                      name, e, self.fail_safe_engaged)
            return self.fail_safe_engaged

    def set_engaged(self, name: str, enabled: bool, engaged_by: str, reason: str) -> None:
        """Admin write path - used by ops tooling, not by loop consumers."""
        r = httpx.post(
            f"{self.base_url}/safety/kill-switch/{name}",
            json={"enabled": enabled, "engaged_by": engaged_by, "reason": reason},
            timeout=self.timeout,
        )
        r.raise_for_status()
        self._store(name, enabled)


# Module-level default instance + convenience functions, per ticket spec:
#   from caia_safety import kill_switch
#   if kill_switch.is_engaged("autofactory"): ...
kill_switch = KillSwitch()


def is_engaged(name: str = "autofactory") -> bool:
    return kill_switch.is_engaged(name)


async def is_engaged_async(name: str = "autofactory") -> bool:
    return await kill_switch.is_engaged_async(name)
