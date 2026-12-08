"""Optional access control (product spec 9.2). With `VERITY_TOKEN` set, every `/api` request except `/api/health` must
present the token (Authorization: Bearer, or a `token` query parameter for event streams). A run can additionally be
shared read-only: its `share` token opens GET requests for that run and nothing else. There are no user accounts."""

from __future__ import annotations

import hmac
import json
import re
import secrets
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse

_RUN_PATH = re.compile(r"^/api/runs/([A-Za-z0-9_.\-]+)(/|$)")


def new_share_token() -> str:
    return secrets.token_urlsafe(18)


def _eq(a: str | None, b: str | None) -> bool:
    return bool(a) and bool(b) and hmac.compare_digest(a.encode(), b.encode())


def share_token_of(runs_dir: Path, run_id: str) -> str | None:
    try:
        return json.loads((runs_dir / run_id / "status.json").read_text(encoding="utf-8")).get("share_token")
    except (OSError, ValueError):
        return None


def make_auth_middleware(token: str | None, runs_dir: Path):
    async def middleware(request: Request, call_next):
        path = request.url.path
        if token is None or not path.startswith("/api/") or path == "/api/health" or request.method == "OPTIONS":
            return await call_next(request)
        header = request.headers.get("authorization", "")
        presented = header[7:] if header.lower().startswith("bearer ") else request.query_params.get("token")
        if _eq(presented, token):
            return await call_next(request)
        share = request.query_params.get("share")
        if share and request.method == "GET":
            m = _RUN_PATH.match(path)
            run_id = m.group(1) if m else request.query_params.get("run_id")
            if run_id and _eq(share, share_token_of(runs_dir, run_id)):
                return await call_next(request)
        return JSONResponse({"detail": "a valid access token is required"}, status_code=401,
                            headers={"WWW-Authenticate": "Bearer"})

    return middleware
