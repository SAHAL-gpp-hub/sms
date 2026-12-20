"""In-memory tracking for background PDF jobs (e.g. class marksheet).

A full-class marksheet can take 10–20s to render even when parallelized — too
long for a synchronous HTTP request that browsers/proxies may time out. Such
jobs are moved to a BackgroundTask, and the client polls a status endpoint
until the rendered PDF is ready.

This store is process-local and requires WEB_CONCURRENCY=1 (the production
default in docker-compose.yml / backend/Dockerfile). Abandoned jobs expire
automatically after _JOB_TTL_SECONDS to prevent memory leaks.
"""

from __future__ import annotations

import threading
import time
import uuid
from typing import Optional

_JOB_TTL_SECONDS = 15 * 60  # 15 minutes
_store: dict[str, dict] = {}
_lock = threading.Lock()


def _prune_expired_locked(now: float) -> None:
    expired = [jid for jid, entry in _store.items() if now - entry.get("created_at", now) > _JOB_TTL_SECONDS]
    for jid in expired:
        _store.pop(jid, None)


def create_job() -> str:
    """Register a new pending job; return its id."""
    jid = str(uuid.uuid4())
    now = time.monotonic()
    with _lock:
        _prune_expired_locked(now)
        _store[jid] = {
            "status": "pending",
            "pdf": None,
            "error": None,
            "file_cache_key": None,
            "created_at": now,
        }
    return jid


def set_done(jid: str, pdf: bytes, file_cache_key: str | None = None) -> None:
    with _lock:
        if jid in _store:
            _store[jid].update({"status": "done", "pdf": pdf, "file_cache_key": file_cache_key})


def set_error(jid: str, msg: str) -> None:
    with _lock:
        if jid in _store:
            _store[jid].update({"status": "error", "error": msg})


def get(jid: str) -> Optional[dict]:
    now = time.monotonic()
    with _lock:
        _prune_expired_locked(now)
        return _store.get(jid)


def cleanup(jid: str) -> None:
    """Remove a finished job from memory (call after the client has fetched it)."""
    with _lock:
        _store.pop(jid, None)
