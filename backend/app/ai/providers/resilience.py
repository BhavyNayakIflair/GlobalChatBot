"""Circuit breaker and plan-based model allow-list helpers for LLM providers."""

import time
from dataclasses import dataclass
from threading import Lock

from app.core.config import settings


@dataclass
class _BreakerState:
    failures: int = 0
    opened_until: float = 0.0


class CircuitBreaker:
    """Thread-safe per-provider circuit breaker."""

    def __init__(self):
        self._lock = Lock()
        self._states: dict[str, _BreakerState] = {}

    def is_open(self, provider_name: str) -> bool:
        now = time.monotonic()
        with self._lock:
            state = self._states.get(provider_name)
            if not state:
                return False
            if state.opened_until > now:
                return True
            if state.opened_until > 0:
                # Cooldown elapsed -> half-open probe allowed
                state.opened_until = 0.0
                state.failures = max(0, settings.llm_circuit_breaker_threshold - 1)
            return False

    def record_success(self, provider_name: str) -> None:
        with self._lock:
            self._states[provider_name] = _BreakerState()

    def record_failure(self, provider_name: str) -> bool:
        threshold = max(1, settings.llm_circuit_breaker_threshold)
        cooldown = max(1, settings.llm_circuit_breaker_cooldown_seconds)
        with self._lock:
            state = self._states.setdefault(provider_name, _BreakerState())
            state.failures += 1
            if state.failures >= threshold:
                state.opened_until = time.monotonic() + cooldown
                return True
            return False

    def reset(self) -> None:
        with self._lock:
            self._states.clear()


circuit_breaker = CircuitBreaker()


def is_model_allowed_for_plan(plan: str | None, provider_name: str, model_name: str | None) -> bool:
    """Check whether (provider, model) is permitted for the tenant plan when an allow-list is configured."""
    allowlist = settings.model_allowlist_by_plan or {}
    if not allowlist:
        return True
    plan_key = (plan or "pro").lower()
    allowed = allowlist.get(plan_key)
    if allowed is None:
        return True
    if "*" in allowed:
        return True
    if provider_name == "mock":
        return True
    candidates = {provider_name}
    if model_name:
        candidates.add(model_name)
        candidates.add(f"{provider_name}:{model_name}")
    return any(c in allowed for c in candidates)
