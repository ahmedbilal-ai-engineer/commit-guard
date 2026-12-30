from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


FindingType = Literal["security", "error", "test", "suggestion"]
AuditSource = Literal["studio", "pre-commit", "pre-push", "github-webhook"]


class AuditRequest(BaseModel):
    diff: str = Field(..., min_length=1, description="Unified git diff or raw code snippet to audit.")
    filename: str | None = Field(default=None, description="Optional file path for language/context detection.")
    repo_url: str | None = Field(default=None, description="Optional repository URL associated with this diff.")
    source: AuditSource = Field(default="studio", description="Origin of the audit request.")


class Finding(BaseModel):
    type: FindingType
    title: str
    line: int = Field(..., ge=1)
    desc: str
    fix: str
    confidence: float = Field(..., ge=0.0, le=1.0)


class PipelineStepTrace(BaseModel):
    step: str
    label: str
    status: Literal["done", "skipped", "error"] = "done"
    summary: str
    duration_ms: int


class AuditResult(BaseModel):
    status: Literal["ok", "error"] = "ok"
    error_message: str | None = None
    tenant_id: str
    filename: str
    language: str
    intent_summary: str
    mode: Literal["mock", "llm"]
    latency_ms: int
    source: AuditSource = "studio"
    repo_url: str | None = None
    steps: list[PipelineStepTrace]
    findings: list[Finding]


class ConnectRepoRequest(BaseModel):
    repo_url: str = Field(..., min_length=10, description="GitHub repository URL, e.g. https://github.com/owner/repo")
    branch: str = Field(default="main", description="Default branch to track.")
    access_token: str | None = Field(default=None, description="Optional GitHub PAT for private repos (never returned).")


class ConnectedRepo(BaseModel):
    id: str
    tenant_id: str
    repo_url: str
    full_name: str
    branch: str
    has_token: bool
    webhook_url: str
    webhook_secret: str
    connected_at: str


class RepoListResponse(BaseModel):
    tenant_id: str
    repos: list[ConnectedRepo]


class AuditRepoCommitRequest(BaseModel):
    repo_url: str = Field(..., min_length=10)
    branch: str = Field(default="main")
    repo_id: str | None = Field(default=None)


class RepoCommitAuditResponse(BaseModel):
    tenant_id: str
    repo_full_name: str
    branch: str
    commit_sha: str
    commit_message: str
    author: str
    files_changed: int
    diff: str
    audit: AuditResult


class BenchmarkCaseResult(BaseModel):
    commit: str
    file: str
    known_defect: str
    target_line: int | None = None
    is_real_bug: bool
    outcome: Literal["Caught", "Missed", "False Alarm", "Clean Pass", "Flagged", "Audit Error", "Skipped"]
    ok: bool
    matched_finding: str | None = None
    finding_count: int = 0
    error_message: str | None = None
    latency_ms: int


class BenchmarkRun(BaseModel):
    mode: Literal["ground-truth", "live-repo"] = "ground-truth"
    tenant_id: str
    suite_name: str
    total_cases: int
    total_known_bugs: int
    actual_bugs_caught: int
    issues_flagged: int = 0
    false_alarms_raised: int
    precision: float | None = None
    recall: float | None = None
    avg_latency_ms: int
    results: list[BenchmarkCaseResult]


class PRInlineComment(BaseModel):
    path: str
    line: int
    body: str
    severity: FindingType


class GitHubWebhookResponse(BaseModel):
    tenant_id: str
    repository: str
    pull_request: int
    status: str
    comments_prepared: int
    comments: list[PRInlineComment]
    audit_summary: str | None = None


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    active_tenant: str
    mode: Literal["mock", "llm"]
    pipeline: str = "langgraph-4-step"


class TenantConfigResponse(BaseModel):
    tenant_id: str
    brand: dict[str, Any]
    rules_preview: list[str]
    benchmark_count: int
