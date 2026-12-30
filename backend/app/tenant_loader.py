from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import HTTPException

# Resolve tenants/ directory cleanly both in local monorepo and on Vercel serverless
_TENANTS_CANDIDATES = [
    Path(__file__).resolve().parents[2] / "tenants",
    Path(__file__).resolve().parents[1] / "tenants",
    Path.cwd() / "tenants",
]
TENANTS_DIR = next((p for p in _TENANTS_CANDIDATES if p.is_dir()), _TENANTS_CANDIDATES[0])

# Map X-Tenant-ID aliases (e.g. from pre-push/pre-commit hooks) to canonical tenant directory names
TENANT_ALIASES: dict[str, str] = {
    "commitguard": "commitguard",
    "tenant-commitguard": "commitguard",
    "meridianpay": "meridianpay",
    "tenant-meridian-fin": "meridianpay",
    "tenant-meridianpay": "meridianpay",
    "kestrelbio": "kestrelbio",
    "tenant-kestrel-bio": "kestrelbio",
    "tenant-kestrelbio": "kestrelbio",
}

_SAFE_TENANT_RE = re.compile(r"^[a-z0-9_-]{2,40}$")

# Strictly partitioned in-memory stores per tenant_id
_TENANT_HISTORY: dict[str, list[dict[str, Any]]] = {}
_TENANT_REPOS: dict[str, list[dict[str, Any]]] = {}
_TENANT_TOKENS: dict[str, dict[str, str]] = {}  # tenant_id -> {repo_id: token} (never serialized)

# Strictly partitioned SSE subscribers: tenant_id -> set of asyncio.Queue
_TENANT_STREAMS: dict[str, set[asyncio.Queue[dict[str, Any]]]] = {}


def get_default_tenant_id() -> str:
    raw = os.getenv("TENANT_ID", "commitguard").strip().lower()
    return TENANT_ALIASES.get(raw, raw)


def resolve_tenant_id(header_tenant_id: str | None = None) -> str:
    """Resolve and validate the active tenant ID. Never falls back to another tenant on invalid input."""
    raw = (header_tenant_id or get_default_tenant_id()).strip().lower()
    canonical = TENANT_ALIASES.get(raw, raw)

    if not _SAFE_TENANT_RE.match(canonical) or canonical.startswith("_"):
        raise HTTPException(status_code=400, detail=f"Invalid tenant identifier: '{raw}'")

    tenant_dir = (TENANTS_DIR / canonical).resolve()
    if not str(tenant_dir).startswith(str(TENANTS_DIR.resolve())) or not tenant_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"Tenant '{canonical}' not found")

    return canonical


def load_tenant_brand(tenant_id: str) -> dict[str, Any]:
    path = TENANTS_DIR / tenant_id / "brand.json"
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"brand.json missing for tenant '{tenant_id}'")
    return json.loads(path.read_text(encoding="utf-8"))


def load_tenant_rules(tenant_id: str) -> str:
    path = TENANTS_DIR / tenant_id / "rules.md"
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"rules.md missing for tenant '{tenant_id}'")
    return path.read_text(encoding="utf-8")


def load_tenant_benchmarks(tenant_id: str) -> dict[str, Any]:
    path = TENANTS_DIR / tenant_id / "benchmarks.json"
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"benchmarks.json missing for tenant '{tenant_id}'")
    return json.loads(path.read_text(encoding="utf-8"))


def record_tenant_history(tenant_id: str, entry: dict[str, Any]) -> None:
    bucket = _TENANT_HISTORY.setdefault(tenant_id, [])
    bucket.insert(0, entry)
    if len(bucket) > 50:
        del bucket[50:]


def get_tenant_history(tenant_id: str) -> list[dict[str, Any]]:
    return list(_TENANT_HISTORY.get(tenant_id, []))


def _parse_github_repo(repo_url: str) -> tuple[str, str]:
    cleaned = repo_url.strip().rstrip("/")
    if cleaned.endswith(".git"):
        cleaned = cleaned[:-4]
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or parsed.netloc.lower() not in {"github.com", "www.github.com"}:
        raise HTTPException(status_code=400, detail="Repository URL must be a valid https://github.com/owner/repo URL")
    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) < 2:
        raise HTTPException(status_code=400, detail="Repository URL must include owner and repository name")
    full_name = f"{parts[0]}/{parts[1]}"
    canonical_url = f"https://github.com/{full_name}"
    return canonical_url, full_name


def save_tenant_repo(
    tenant_id: str,
    repo_url: str,
    branch: str = "main",
    access_token: str | None = None,
    api_base_url: str = "http://localhost:8000",
) -> dict[str, Any]:
    canonical_url, full_name = _parse_github_repo(repo_url)
    repos = _TENANT_REPOS.setdefault(tenant_id, [])

    # Update existing entry for this tenant if already connected
    existing = next((r for r in repos if r["full_name"].lower() == full_name.lower()), None)
    if existing:
        existing["branch"] = branch.strip() or "main"
        if access_token:
            _TENANT_TOKENS.setdefault(tenant_id, {})[existing["id"]] = access_token.strip()
            existing["has_token"] = True
        return existing

    repo_id = f"repo_{secrets.token_hex(6)}"
    webhook_secret = f"cg_whsec_{secrets.token_hex(16)}"
    record = {
        "id": repo_id,
        "tenant_id": tenant_id,
        "repo_url": canonical_url,
        "full_name": full_name,
        "branch": branch.strip() or "main",
        "has_token": bool(access_token and access_token.strip()),
        "webhook_url": f"{api_base_url.rstrip('/')}/v1/webhooks/github?tenant_id={tenant_id}",
        "webhook_secret": webhook_secret,
        "connected_at": datetime.now(timezone.utc).isoformat(),
    }
    if access_token and access_token.strip():
        _TENANT_TOKENS.setdefault(tenant_id, {})[repo_id] = access_token.strip()

    repos.insert(0, record)
    return record


def list_tenant_repos(tenant_id: str) -> list[dict[str, Any]]:
    return list(_TENANT_REPOS.get(tenant_id, []))


def get_tenant_repo_token(tenant_id: str, repo_id: str | None) -> str | None:
    if not repo_id:
        return None
    return _TENANT_TOKENS.get(tenant_id, {}).get(repo_id)


def subscribe_tenant_stream(tenant_id: str) -> asyncio.Queue[dict[str, Any]]:
    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
    _TENANT_STREAMS.setdefault(tenant_id, set()).add(queue)
    return queue


def unsubscribe_tenant_stream(tenant_id: str, queue: asyncio.Queue[dict[str, Any]]) -> None:
    subs = _TENANT_STREAMS.get(tenant_id)
    if subs:
        subs.discard(queue)


async def broadcast_tenant_event(tenant_id: str, event: str, data: dict[str, Any]) -> None:
    """Broadcasts an SSE event strictly to listeners connected to `tenant_id`."""
    subs = list(_TENANT_STREAMS.get(tenant_id, set()))
    payload = {"event": event, "data": data}
    for q in subs:
        try:
            q.put_nowait(payload)
        except asyncio.QueueFull:
            pass
