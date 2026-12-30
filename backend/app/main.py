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
    AuditRepoCommitRequest,
    AuditRequest,
    AuditResult,
    BenchmarkCaseResult,
    BenchmarkRun,
    ConnectedRepo,
    ConnectRepoRequest,
    GitHubWebhookResponse,
    HealthResponse,
    PRInlineComment,
    RepoCommitAuditResponse,
    RepoListResponse,
    TenantConfigResponse,
)
from .tenant_loader import (
    _parse_github_repo,
    broadcast_tenant_event,
    get_tenant_history,
    get_tenant_repo_token,
    list_tenant_repos,
    load_tenant_benchmarks,
    load_tenant_brand,
    load_tenant_rules,
    resolve_tenant_id,
    save_tenant_repo,
    subscribe_tenant_stream,
    unsubscribe_tenant_stream,
)

load_dotenv()

app = FastAPI(
    title="CommitGuard Multi-Tenant Audit API",
    version="1.3.0",
    description="White-label 4-step LangGraph code review engine with strict per-tenant isolation and live SSE pre-commit bridge.",
)

cors_origins = [
    o.strip()
    for o in os.getenv("CORS_ORIGINS", "https://commit-guard.vercel.app,http://localhost:3000,http://127.0.0.1:3000").split(",")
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

_CODE_EXTS = (".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".java", ".rb", ".rs", ".sql", ".sh")


def _github_headers(token: str | None) -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "CommitGuard-Auditor",
        "Cache-Control": "no-cache",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _select_code_files(files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Returns all auditable files with text patches (including tests/)."""
    with_patches = [
        f for f in files
        if f.get("patch") and "package-lock.json" not in f.get("filename", "").lower()
    ]
    code_files = [
        f for f in with_patches
        if f.get("filename", "").lower().endswith(_CODE_EXTS)
    ]
    return code_files if code_files else with_patches


async def _broadcast_audit_lifecycle(tenant_id: str, diff: str, result: AuditResult) -> None:
    await broadcast_tenant_event(
        tenant_id,
        "audit_started",
        {
            "tenant_id": tenant_id,
            "filename": result.filename,
            "diff": diff,
            "source": result.source,
            "repo_url": result.repo_url,
        },
    )
    for idx, step in enumerate(result.steps):
        await broadcast_tenant_event(
            tenant_id,
            "audit_step",
            {"index": idx, **step.model_dump()},
        )
    await broadcast_tenant_event(
        tenant_id,
        "audit_complete",
        {**result.model_dump(), "diff": diff},
    )


@app.get("/")
def root() -> dict[str, str]:
    return {"service": "CommitGuard Multi-Tenant Audit API", "docs": "/docs", "health": "/health"}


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


@app.post("/v1/repos", response_model=ConnectedRepo)
def connect_repo(
    payload: ConnectRepoRequest,
    request: Request,
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID"),
) -> ConnectedRepo:
    tenant_id = resolve_tenant_id(x_tenant_id)
    base_url = str(request.base_url).rstrip("/")
    record = save_tenant_repo(
        tenant_id=tenant_id,
        repo_url=payload.repo_url,
        branch=payload.branch,
        access_token=payload.access_token,
        api_base_url=base_url,
    )
    return ConnectedRepo(**record)


@app.get("/v1/repos", response_model=RepoListResponse)
def get_repos(
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID"),
) -> RepoListResponse:
    tenant_id = resolve_tenant_id(x_tenant_id)
    repos = [ConnectedRepo(**r) for r in list_tenant_repos(tenant_id)]
    return RepoListResponse(tenant_id=tenant_id, repos=repos)


@app.post("/v1/repos/audit-latest", response_model=RepoCommitAuditResponse)
async def audit_latest_repo_commit(
    payload: AuditRepoCommitRequest,
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID"),
) -> RepoCommitAuditResponse:
    """Fetches the true latest commit on the branch from GitHub (uncached) and audits all code files including tests/."""
    tenant_id = resolve_tenant_id(x_tenant_id)
    canonical_url, full_name = _parse_github_repo(payload.repo_url)
    branch = payload.branch.strip() or "main"

    token = get_tenant_repo_token(tenant_id, payload.repo_id) or os.getenv("GITHUB_TOKEN", "").strip()
    headers = _github_headers(token)

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.get(f"https://api.github.com/repos/{full_name}/commits/{branch}", headers=headers)
            if r.status_code == 404:
                raise HTTPException(
                    status_code=404,
                    detail=f"Repository '{full_name}' (branch '{branch}') not found or private. Add a GitHub PAT or check the branch name.",
                )
            if r.status_code == 403:
                raise HTTPException(
                    status_code=429,
                    detail="GitHub API rate limit exceeded. Add a GitHub PAT in Connect Repo to increase limits.",
                )
            r.raise_for_status()
            commit_data = r.json()
    except HTTPException:
        raise
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"GitHub API request failed: {exc}") from exc

    code_files = _select_code_files(commit_data.get("files", []))
    if not code_files:
        raise HTTPException(status_code=422, detail="Latest commit has no text patch/diff to audit.")

    # Audit every code file in the commit; display the file with the most findings (or first code file)
    best_file = code_files[0]
    best_audit: AuditResult | None = None
    for f in code_files:
        a = run_audit_pipeline(tenant_id=tenant_id, diff=f["patch"], filename=f["filename"])
        if best_audit is None or len(a.findings) > len(best_audit.findings):
            best_audit = a
            best_file = f

    assert best_audit is not None
    best_audit.source = "github-webhook"
    best_audit.repo_url = canonical_url

    sha = str(commit_data.get("sha", ""))[:7]
    message = str((commit_data.get("commit") or {}).get("message", "")).splitlines()[0]
    author = str(((commit_data.get("commit") or {}).get("author") or {}).get("name", "unknown"))

    return RepoCommitAuditResponse(
        tenant_id=tenant_id,
        repo_full_name=full_name,
        branch=branch,
        commit_sha=sha,
        commit_message=message,
        author=author,
        files_changed=len(code_files),
        diff=best_file["patch"],
        audit=best_audit,
    )


@app.get("/v1/stream/{tenant_id}")
async def stream_tenant_events(tenant_id: str, request: Request) -> StreamingResponse:
    canonical = resolve_tenant_id(tenant_id)
    queue = subscribe_tenant_stream(canonical)

    async def event_generator():
        try:
            yield f"event: connected\ndata: {json.dumps({'tenant_id': canonical, 'status': 'listening'})}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"event: {msg['event']}\ndata: {json.dumps(msg['data'])}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            unsubscribe_tenant_stream(canonical, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/v1/audit", response_model=AuditResult)
async def audit_diff(
    payload: AuditRequest,
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID"),
) -> AuditResult:
    tenant_id = resolve_tenant_id(x_tenant_id)
    result = run_audit_pipeline(
        tenant_id=tenant_id,
        diff=payload.diff,
        filename=payload.filename,
    )
    result.source = payload.source
    result.repo_url = payload.repo_url

    if payload.source != "studio":
        await _broadcast_audit_lifecycle(tenant_id, payload.diff, result)

    return result


@app.post("/v1/audit/stream")
async def audit_diff_stream(
    payload: AuditRequest,
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID"),
) -> StreamingResponse:
    tenant_id = resolve_tenant_id(x_tenant_id)
    result = run_audit_pipeline(
        tenant_id=tenant_id,
        diff=payload.diff,
        filename=payload.filename,
    )
    result.source = payload.source
    result.repo_url = payload.repo_url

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


@app.post("/v1/benchmark/repo", response_model=BenchmarkRun)
async def benchmark_connected_repo(
    payload: AuditRepoCommitRequest,
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID"),
) -> BenchmarkRun:
    """Fetches the last 5 real commits from a connected GitHub repo and audits every code file (including tests/)."""
    tenant_id = resolve_tenant_id(x_tenant_id)
    _, full_name = _parse_github_repo(payload.repo_url)
    branch = payload.branch.strip() or "main"

    token = get_tenant_repo_token(tenant_id, payload.repo_id) or os.getenv("GITHUB_TOKEN", "").strip()
    headers = _github_headers(token)

    try:
        async with httpx.AsyncClient(timeout=25.0) as client:
            list_res = await client.get(
                f"https://api.github.com/repos/{full_name}/commits",
                params={"sha": branch, "per_page": 5},
                headers=headers,
            )
            if list_res.status_code == 404:
                raise HTTPException(
                    status_code=404,
                    detail=f"Repository '{full_name}' (branch '{branch}') not found or private.",
                )
            if list_res.status_code == 403:
                raise HTTPException(
                    status_code=429,
                    detail="GitHub API rate limit exceeded. Add a GitHub PAT in Connect Repo to continue.",
                )
            list_res.raise_for_status()
            commits = list_res.json()

            results: list[BenchmarkCaseResult] = []
            total_issues_flagged = 0
            total_latency = 0

            for item in commits[:5]:
                sha_full = item.get("sha", "")
                sha_short = sha_full[:7]
                msg = str((item.get("commit") or {}).get("message", "")).splitlines()[0]

                detail_res = await client.get(
                    f"https://api.github.com/repos/{full_name}/commits/{sha_full}",
                    headers=headers,
                )
                if detail_res.status_code != 200:
                    err_msg = f"GitHub API HTTP {detail_res.status_code} fetching commit {sha_short}"
                    results.append(
                        BenchmarkCaseResult(
                            commit=sha_short,
                            file="(fetch failed)",
                            known_defect=msg or sha_short,
                            target_line=None,
                            is_real_bug=False,
                            outcome="Audit Error",
                            ok=False,
                            error_message=err_msg,
                            latency_ms=0,
                        )
                    )
                    continue

                detail = detail_res.json()
                code_files = _select_code_files(detail.get("files", []))
                if not code_files:
                    results.append(
                        BenchmarkCaseResult(
                            commit=sha_short,
                            file="(no code diff)",
                            known_defect=msg or "No code patch",
                            target_line=None,
                            is_real_bug=False,
                            outcome="Skipped",
                            ok=True,
                            latency_ms=0,
                        )
                    )
                    continue

                all_findings = []
                primary_file = code_files[0]["filename"]
                commit_latency = 0
                commit_error: str | None = None

                for f in code_files:
                    audit = run_audit_pipeline(
                        tenant_id=tenant_id,
                        diff=f["patch"],
                        filename=f["filename"],
                        record=False,
                    )
                    commit_latency += audit.latency_ms
                    if audit.status == "error":
                        commit_error = audit.error_message
                        break
                    if audit.findings:
                        if not all_findings:
                            primary_file = f["filename"]
                        all_findings.extend(audit.findings)

                total_latency += commit_latency

                if commit_error:
                    results.append(
                        BenchmarkCaseResult(
                            commit=sha_short,
                            file=primary_file,
                            known_defect=msg[:80],
                            target_line=None,
                            is_real_bug=False,
                            outcome="Audit Error",
                            ok=False,
                            error_message=commit_error,
                            latency_ms=commit_latency,
                        )
                    )
                elif all_findings:
                    total_issues_flagged += len(all_findings)
                    top = all_findings[0]
                    results.append(
                        BenchmarkCaseResult(
                            commit=sha_short,
                            file=primary_file,
                            known_defect=msg[:80],
                            target_line=top.line,
                            is_real_bug=True,
                            outcome="Flagged",
                            ok=True,
                            matched_finding=f"{top.title} (+{len(all_findings) - 1} more)" if len(all_findings) > 1 else top.title,
                            finding_count=len(all_findings),
                            latency_ms=commit_latency,
                        )
                    )
                else:
                    results.append(
                        BenchmarkCaseResult(
                            commit=sha_short,
                            file=primary_file,
                            known_defect=msg[:80] or "Clean commit",
                            target_line=None,
                            is_real_bug=False,
                            outcome="Clean Pass",
                            ok=True,
                            matched_finding=None,
                            finding_count=0,
                            latency_ms=commit_latency,
                        )
                    )
    except HTTPException:
        raise
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"GitHub API request failed: {exc}") from exc

    avg_lat = round(total_latency / len(results)) if results else 0
    return BenchmarkRun(
        mode="live-repo",
        tenant_id=tenant_id,
        suite_name=f"{full_name} ({branch}) — Live Commit History",
        total_cases=len(results),
        total_known_bugs=0,
        actual_bugs_caught=total_issues_flagged,
        issues_flagged=total_issues_flagged,
        false_alarms_raised=0,
        precision=None,
        recall=None,
        avg_latency_ms=avg_lat,
        results=results,
    )


@app.get("/v1/history")
def tenant_history(
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID"),
) -> dict[str, Any]:
    tenant_id = resolve_tenant_id(x_tenant_id)
    return {"tenant_id": tenant_id, "history": get_tenant_history(tenant_id)}


@app.post("/v1/webhooks/github", response_model=GitHubWebhookResponse)
async def github_pr_webhook(
    request: Request,
    tenant_id_query: str | None = None,
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID"),
) -> GitHubWebhookResponse:
    raw_tenant = x_tenant_id or request.query_params.get("tenant_id") or tenant_id_query
    tenant_id = resolve_tenant_id(raw_tenant)
    body = await request.json()

    action = body.get("action", "opened")
    pr = body.get("pull_request") or {}
    repo = body.get("repository") or {}
    repo_full_name = repo.get("full_name", "unknown/repo")
    repo_html_url = repo.get("html_url") or f"https://github.com/{repo_full_name}"
    pr_number = int(pr.get("number", body.get("number", 0)))

    if pr and action not in {"opened", "synchronize", "reopened"}:
        return GitHubWebhookResponse(
            tenant_id=tenant_id,
            repository=repo_full_name,
            pull_request=pr_number,
            status=f"ignored_action:{action}",
            comments_prepared=0,
            comments=[],
        )

    diff_text = body.get("diff") or ""
    diff_url = pr.get("diff_url") or body.get("compare")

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
    audit.source = "github-webhook"
    audit.repo_url = repo_html_url

    await _broadcast_audit_lifecycle(tenant_id, diff_text, audit)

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
        status="audited" if audit.status == "ok" else "error",
        comments_prepared=len(comments),
        comments=comments,
        audit_summary=audit.error_message or audit.intent_summary,
    )
