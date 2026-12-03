"""Ponawianie wywołań z rosnącym odstępem (1 s, 2 s, 4 s ...)."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")
logger = logging.getLogger(__name__)


class RetryExhausted(Exception):
    def __init__(self, last_error: BaseException, attempts: int) -> None:
        super().__init__(str(last_error))
        self.last_error = last_error
        self.attempts = attempts


def call_with_retry(
    fn: Callable[[int], T],
    *,
    is_transient: Callable[[BaseException], bool],
    max_attempts: int = 3,
    base_delay_s: float = 1.0,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[T, int]:
    """Wywołuje ``fn(attempt)``; ponawia tylko błędy przejściowe.

    Zwraca (wynik, liczba_prób). Błąd nieprzejściowy jest przepuszczany od razu,
    po wyczerpaniu prób rzucany jest ``RetryExhausted``.
    """
    for attempt in range(1, max_attempts + 1):
        try:
            return fn(attempt), attempt
        except BaseException as exc:
            if not is_transient(exc):
                raise
            if attempt == max_attempts:
                raise RetryExhausted(exc, attempt) from exc
            delay = base_delay_s * (2 ** (attempt - 1))
            logger.warning(
                "transient_error_retry",
                extra={"attempt": attempt, "delay_s": delay, "error": type(exc).__name__},
            )
            sleep(delay)
    raise AssertionError("unreachable")  # pragma: no cover
