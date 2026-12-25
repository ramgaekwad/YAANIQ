"""Loopback rehearsal controls. No per-user or per-route monitoring data."""

from contextlib import closing
import logging
import sqlite3
from time import monotonic

from fastapi import Request
from fastapi.responses import JSONResponse

from ..repo.deliveries import MAX_ATTEMPTS
from ..repo.migrations import VERSION

log = logging.getLogger(__name__)


def database_ready(path):
    try:
        with closing(
            sqlite3.connect(
                path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.25
            )
        ) as db:
            return (
                db.execute("PRAGMA user_version").fetchone()[0] == VERSION
                and not db.execute(
                    "SELECT 1 FROM moderation_deliveries WHERE notification_id IS NULL AND attempts>=? LIMIT 1",
                    (MAX_ATTEMPTS,),
                ).fetchone()
            )
    except sqlite3.Error:
        return False


def configure(api, path):
    api.state.last_delivery_check = None
    totals = {"requests": 0, "server_errors": 0}

    @api.get("/readyz")
    def readiness():
        last = api.state.last_delivery_check
        ready = (
            last is not None
            and monotonic() - last < 10
            and not api.state.delivery_task.done()
            and database_ready(path)
        )
        return JSONResponse(
            {"ready": ready, **totals}, status_code=200 if ready else 503
        )

    @api.middleware("http")
    async def local_only(request: Request, call_next):
        if request.url.scheme != "https":
            return JSONResponse({"detail": "HTTPS required"}, 403)
        if request.method not in {"GET", "HEAD"} and request.headers.get(
            "origin"
        ) != str(request.base_url).rstrip("/"):
            return JSONResponse({"detail": "Origin denied"}, 403)
        try:
            response = await call_next(request)
        except Exception:
            response = JSONResponse({"detail": "Rehearsal unavailable"}, 500)
        if request.url.path != "/readyz":
            totals["requests"] += 1
            if response.status_code >= 500:
                totals["server_errors"] += 1
                log.error("Staging request failed (%d)", response.status_code)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
                "Referrer-Policy": "no-referrer",
                "Permissions-Policy": "geolocation=(), camera=(), microphone=()",
                "X-Content-Type-Options": "nosniff",
            }
        )
        return response
