"""Wywoływanie modułów analitycznych.

``CeleryDispatcher`` wysyła zadanie ``<moduł>.analyze`` na kolejkę modułu i
czeka na wynik z timeoutem z rejestru. Błędy przejściowe (timeout, brak
połączenia z brokerem) są ponawiane z odstępem 1 s, 2 s, 4 s. Odpowiedź
``status="error"`` od modułu to błąd danych - bez ponawiania.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from typing import Any, Protocol

from pydantic import ValidationError

from ecg_backend.registry import ModuleSpec
from ecg_backend.services.retry import RetryExhausted, call_with_retry
from shared.contracts.module_contract import ModuleResponse

logger = logging.getLogger(__name__)


class DispatchError(Exception):
    def __init__(self, code: str, message: str, attempts: int, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.attempts = attempts
        self.details = details or {}


class Dispatcher(Protocol):
    def call(self, spec: ModuleSpec, request: dict[str, Any]) -> tuple[ModuleResponse, int]: ...


def _is_transient(exc: BaseException) -> bool:
    from celery.exceptions import TimeoutError as CeleryTimeout
    from kombu.exceptions import OperationalError

    transient: tuple[type[BaseException], ...] = (CeleryTimeout, OperationalError, ConnectionError, TimeoutError)
    try:
        from redis.exceptions import ConnectionError as RedisConnectionError
        from redis.exceptions import TimeoutError as RedisTimeout

        transient += (RedisConnectionError, RedisTimeout)
    except ImportError:  # pragma: no cover
        pass
    return isinstance(exc, transient)


def _parse_response(spec: ModuleSpec, raw: Any, attempts: int) -> ModuleResponse:
    try:
        return ModuleResponse.model_validate(raw)
    except ValidationError as exc:
        raise DispatchError(
            "MODULE_CONTRACT_VIOLATION",
            f"Moduł {spec.name} zwrócił odpowiedź niezgodną z kontraktem",
            attempts,
            {"errors": exc.errors(include_url=False)[:5]},
        ) from None


class CeleryDispatcher:
    def __init__(
        self,
        celery_app: Any,
        max_attempts: int = 3,
        base_delay_s: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
        is_transient: Callable[[BaseException], bool] = _is_transient,
    ) -> None:
        self.celery_app = celery_app
        self.max_attempts = max_attempts
        self.base_delay_s = base_delay_s
        self.sleep = sleep
        self.is_transient = is_transient

    def _send_and_wait(self, spec: ModuleSpec, request: dict[str, Any], attempt: int) -> Any:
        logger.info("module_call", extra={"module_name": spec.name, "task": spec.task, "attempt": attempt})
        result = self.celery_app.send_task(
            spec.task,
            kwargs={"request": request},
            queue=spec.queue,
            headers={"request_id": request.get("metadata", {}).get("request_id")},
        )
        try:
            return result.get(timeout=spec.timeout_s, disable_sync_subtasks=False, propagate=True)
        except BaseException as exc:
            if self.is_transient(exc):
                try:
                    result.revoke()
                except Exception:  # noqa: BLE001 - revoke to best-effort
                    pass
            raise

    def call(self, spec: ModuleSpec, request: dict[str, Any]) -> tuple[ModuleResponse, int]:
        attempts_box = {"n": 0}

        def attempt_fn(attempt: int) -> Any:
            attempts_box["n"] = attempt
            return self._send_and_wait(spec, request, attempt)

        try:
            raw, attempts = call_with_retry(
                attempt_fn,
                is_transient=self.is_transient,
                max_attempts=self.max_attempts,
                base_delay_s=self.base_delay_s,
                sleep=self.sleep,
            )
        except RetryExhausted as exc:
            raise DispatchError(
                "MODULE_TIMEOUT",
                f"Moduł {spec.name} nie odpowiedział po {exc.attempts} próbach",
                exc.attempts,
                {"last_error": type(exc.last_error).__name__, "timeout_s": spec.timeout_s},
            ) from None
        except Exception as exc:  # wyjątek rzucony wewnątrz modułu
            raise DispatchError(
                "MODULE_EXCEPTION",
                f"Moduł {spec.name} zakończył się wyjątkiem: {type(exc).__name__}: {exc}",
                attempts_box["n"],
            ) from None
        return _parse_response(spec, raw, attempts), attempts


class LocalDispatcher:
    """Wywołuje funkcje Pythona bezpośrednio (tryb ``mock`` i testy)."""

    def __init__(self, handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any]]]) -> None:
        self.handlers = handlers

    def call(self, spec: ModuleSpec, request: dict[str, Any]) -> tuple[ModuleResponse, int]:
        handler = self.handlers.get(spec.task)
        if handler is None:
            raise DispatchError("MODULE_UNAVAILABLE", f"Brak implementacji zadania {spec.task}", 1)
        try:
            # przejście przez JSON jak w Celery - wychwytuje np. typy numpy w wynikach
            raw = json.loads(json.dumps(handler(json.loads(json.dumps(request)))))
        except Exception as exc:
            raise DispatchError(
                "MODULE_EXCEPTION", f"Moduł {spec.name} zakończył się wyjątkiem: {exc}", 1
            ) from None
        return _parse_response(spec, raw, 1), 1
