"""Rolling-window cost cap (USD/hour). Code-gated, NOT LLM-decided.

Extracted from caia-self-healer/app/llm_diagnose.py.
"""
from __future__ import annotations
import threading
import time


class CostCap:
    def __init__(self, cap_usd_per_hour: float, window_seconds: int = 3600) -> None:
        self.cap = cap_usd_per_hour
        self.window = window_seconds
        self._lock = threading.Lock()
        self._entries: list[tuple[float, float]] = []

    def _prune(self) -> None:
        cutoff = time.time() - self.window
        self._entries = [(t, c) for t, c in self._entries if t >= cutoff]

    def spent(self) -> float:
        with self._lock:
            self._prune()
            return sum(c for _, c in self._entries)

    def available(self, estimated_next_call_usd: float) -> bool:
        return (self.spent() + estimated_next_call_usd) <= self.cap

    def record(self, cost_usd: float) -> None:
        with self._lock:
            self._entries.append((time.time(), cost_usd))
