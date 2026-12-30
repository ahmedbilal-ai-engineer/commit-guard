from __future__ import annotations

import asyncio
import json
import os
from typing import Any

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from .agent import is_mock_mode, run_audit_pipeline
from .benchmark import run_tenant_benchmark
from .models import (
    AuditRequest,
    AuditResult,
    BenchmarkRun,
    GitHubWebhookResponse,
    HealthResponse,
    PRInlineComment,
    TenantConfigResponse,
)
from .tenant_loader import (
    get_tenant_history,
    load_tenant_benchmarks,
    load_tenant_brand,
    load_tenant_rules,
    resolve_tenant_id,
)

load_dotenv()

app = FastAPI(
    title="CommitGuard Multi-Tenant Audit API",
    version="1.0.0",
    description="White-label 4-step LangGraph code review engine with strict per-tenant isolation.",
)

cors_origins = [
    o.strip()
    for o in os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
    if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins if "*" not in cors_origins else ["*"],
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", response_model=HealthResponse)
def health(x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID")) -> HealthResponse:
    tenant_id = resolve_tenant_id(x_tenant_id)
    return HealthResponse(
        status="ok",
        active_tenant=tenant_id,
        mode="mock" if is_mock_mode() else "llm",
    )


@app.get("/v1/tenant/config", response_model=TenantConfigResponse)
def get_tenant_config(
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID"),
) -> TenantConfigResponse:
    """Returns ONLY the active tenant's brand config and sample diffs. Never leaks other tenants."""
    tenant_id = resolve_tenant_id(x_tenant_id)
    brand = load_tenant_brand(tenant_id)
    rules_md = load_tenant_rules(tenant_id)
    benchmarks = load_tenant_benchmarks(tenant_id)

    headings = [line.lstrip("# ").strip() for line in rules_md.splitlines() if line.startswith("## ")]

    return TenantConfigResponse(
        tenant_id=tenant_id,
        brand=brand,
        rules_preview=headings,
        benchmark_count=len(benchmarks.get("cases", [])),
    )


@app.post("/v1/audit", response_model=AuditResult)
def audit_diff(
    payload: AuditRequest,
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID"),
) -> AuditResult:
    tenant_id = resolve_tenant_id(x_tenant_id)
    return run_audit_pipeline(
        tenant_id=tenant_id,
        diff=payload.diff,
        filename=payload.filename,
    )


@app.post("/v1/audit/stream")
async def audit_diff_stream(
    payload: AuditRequest,
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID"),
) -> StreamingResponse:
    """Server-Sent Events endpoint streaming each of the 4 LangGraph pipeline stages."""
    tenant_id = resolve_tenant_id(x_tenant_id)
    result = run_audit_pipeline(
        tenant_id=tenant_id,
        diff=payload.diff,
        filename=payload.filename,
    )

    async def event_generator():
        for idx, step in enumerate(result.steps):
            yield f"event: step\ndata: {json.dumps({'index': idx, **step.model_dump()})}\n\n"
            await asyncio.sleep(0.32)
        yield f"event: complete\ndata: {result.model_dump_json()}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.post("/v1/benchmark/run", response_model=BenchmarkRun)
def benchmark_run(
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID"),
) -> BenchmarkRun:
    tenant_id = resolve_tenant_id(x_tenant_id)
    return run_tenant_benchmark(tenant_id)


@app.get("/v1/history")
def tenant_history(
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID"),
) -> dict[str, Any]:
    tenant_id = resolve_tenant_id(x_tenant_id)
    return {"tenant_id": tenant_id, "history": get_tenant_history(tenant_id)}


@app.post("/v1/webhooks/github", response_model=GitHubWebhookResponse)
async def github_pr_webhook(
    request: Request,
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID"),
) -> GitHubWebhookResponse:
    """
    Receives GitHub pull_request webhook events, fetches the PR diff via GitHub API,
    runs the 4-step LangGraph audit, and prepares structured inline PR comments.
    """
    tenant_id = resolve_tenant_id(x_tenant_id)
    body = await request.json()

    action = body.get("action", "opened")
    pr = body.get("pull_request") or {}
    repo = body.get("repository") or {}
    repo_full_name = repo.get("full_name", "unknown/repo")
    pr_number = int(pr.get("number", body.get("number", 0)))

    if action not in {"opened", "synchronize", "reopened"}:
        return GitHubWebhookResponse(
            tenant_id=tenant_id,
            repository=repo_full_name,
            pull_request=pr_number,
            status=f"ignored_action:{action}",
            comments_prepared=0,
            comments=[],
        )

    diff_text = body.get("diff") or ""
    diff_url = pr.get("diff_url")

    if not diff_text and diff_url:
        headers = {"Accept": "application/vnd.github.v3.diff"}
        gh_token = os.getenv("GITHUB_TOKEN", "").strip()
        if gh_token:
            headers["Authorization"] = f"Bearer {gh_token}"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                r = await client.get(diff_url, headers=headers)
                r.raise_for_status()
                diff_text = r.text
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail=f"Failed to fetch PR diff: {exc}") from exc

    if not diff_text:
        raise HTTPException(status_code=400, detail="Webhook payload missing pull_request.diff_url or diff content")

    audit = run_audit_pipeline(tenant_id=tenant_id, diff=diff_text, filename=pr.get("title"))

    comments = [
        PRInlineComment(
            path=audit.filename,
            line=f.line,
            severity=f.type,
            body=f"**[{f.type.upper()}] {f.title}** (confidence {int(f.confidence * 100)}%)\n\n{f.desc}\n\n**Suggested Fix:** `{f.fix}`",
        )
        for f in audit.findings
    ]

    return GitHubWebhookResponse(
        tenant_id=tenant_id,
        repository=repo_full_name,
        pull_request=pr_number,
        status="audited",
        comments_prepared=len(comments),
        comments=comments,
        audit_summary=audit.intent_summary,
    )
