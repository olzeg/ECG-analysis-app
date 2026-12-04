"""Kontekst żądania/analizy przekazywany do logów."""

from contextvars import ContextVar

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
analysis_id_var: ContextVar[str | None] = ContextVar("analysis_id", default=None)
