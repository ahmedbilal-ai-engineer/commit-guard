from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any
from fastapi import HTTPException

# Resolve repository root -> tenants/
REPO_ROOT = Path(__file__).resolve().parents[2]
TENANTS_DIR = REPO_ROOT / "tenants"

# Map X-Tenant-ID aliases (e.g. from pre-push hooks) to canonical tenant directory names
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

# Strictly partitioned in-memory review history: tenant_id -> list of audit summaries
_TENANT_HISTORY: dict[str, list[dict[str, Any]]] = {}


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
