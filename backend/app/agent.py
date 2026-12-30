from __future__ import annotations

import json
import os
import re
import time
from typing import Any, TypedDict

import httpx
from langgraph.graph import END, StateGraph

from .models import AuditResult, Finding, PipelineStepTrace
from .tenant_loader import load_tenant_rules, record_tenant_history


class ParsedLine(TypedDict):
    line: int
    kind: str  # "add" | "del" | "ctx"
    code: str


class AgentState(TypedDict):
    tenant_id: str
    diff: str
    filename: str
    rules_md: str
    language: str
    parsed_lines: list[ParsedLine]
    intent_summary: str
    raw_findings: list[dict[str, Any]]
    final_findings: list[Finding]
    steps: list[PipelineStepTrace]
    mode: str  # "mock" | "llm"
    error_message: str | None


_HUNK_RE = re.compile(r"^@@\s+-\d+(?:,\d+)?\s+\+(\d+)(?:,\d+)?\s+@@")


def is_mock_mode() -> bool:
    flag = os.getenv("MOCK_LLM", "true").strip().lower()
    if flag in {"1", "true", "yes"}:
        return True
    has_key = bool(os.getenv("GEMINI_API_KEY") or os.getenv("OPENAI_API_KEY"))
    return not has_key


def detect_language(filename: str, diff: str) -> str:
    lower = filename.lower()
    if lower.endswith(".py") or "def " in diff:
        return "python"
    if lower.endswith(".go") or "func " in diff:
        return "go"
    if lower.endswith((".ts", ".tsx")):
        return "typescript"
    if lower.endswith((".js", ".jsx")):
        return "javascript"
    if lower.endswith(".sql"):
        return "sql"
    return "text"


def parse_unified_diff(diff: str) -> tuple[str | None, list[ParsedLine]]:
    detected_file: str | None = None
    parsed: list[ParsedLine] = []
    cur_line = 1

    for raw in diff.splitlines():
        if raw.startswith("+++ b/"):
            detected_file = raw[6:].strip()
            continue
        if raw.startswith("--- ") or raw.startswith("diff --git") or raw.startswith("index "):
            continue
        m = _HUNK_RE.match(raw)
        if m:
            cur_line = int(m.group(1))
            continue
        if raw.startswith("+") and not raw.startswith("+++"):
            parsed.append({"line": cur_line, "kind": "add", "code": raw[1:]})
            cur_line += 1
        elif raw.startswith("-") and not raw.startswith("---"):
            parsed.append({"line": cur_line, "kind": "del", "code": raw[1:]})
        else:
            code = raw[1:] if raw.startswith(" ") else raw
            parsed.append({"line": cur_line, "kind": "ctx", "code": code})
            cur_line += 1

    return detected_file, parsed


def _parse_llm_findings(text: str) -> list[dict[str, Any]]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    data = json.loads(cleaned)
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        return data.get("findings", [])
    return []


_CACHED_GEMINI_MODEL: str | None = None


def _discover_gemini_flash_model(api_key: str) -> str | None:
    """Dynamically discovers an active Gemini Flash model supporting generateContent."""
    global _CACHED_GEMINI_MODEL
    if _CACHED_GEMINI_MODEL:
        return _CACHED_GEMINI_MODEL
    try:
        resp = httpx.get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            params={"key": api_key},
            timeout=10.0,
        )
        if resp.status_code != 200:
            return None
        models = resp.json().get("models", [])
        flash_names: list[str] = []
        any_gemini: list[str] = []
        for item in models:
            name = str(item.get("name", "")).removeprefix("models/")
            methods = item.get("supportedGenerationMethods") or []
            if "generateContent" not in methods or "gemini" not in name:
                continue
            if "flash" in name and "lite" not in name and "tts" not in name and "image" not in name:
                flash_names.append(name)
            elif "flash" in name:
                any_gemini.append(name)
        chosen = (sorted(flash_names, reverse=True) or sorted(any_gemini, reverse=True) or [None])[0]
        if chosen:
            _CACHED_GEMINI_MODEL = chosen
        return chosen
    except Exception:
        return None


def _call_llm_json(system_prompt: str, user_prompt: str) -> tuple[list[dict[str, Any]] | None, str | None]:
    """Call Gemini or OpenAI REST API for structured JSON findings when MOCK_LLM=false.
    Surfaces exact HTTP status codes and error bodies instead of silently swallowing failures."""
    global _CACHED_GEMINI_MODEL
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip().strip('"').strip("'")
    openai_key = os.getenv("OPENAI_API_KEY", "").strip().strip('"').strip("'")
    model = os.getenv("LLM_MODEL", "gemini-2.5-flash").strip()

    if gemini_key:
        seed = [m for m in (_CACHED_GEMINI_MODEL, model, "gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-flash-latest") if m]
        candidates: list[str] = list(dict.fromkeys(seed))
        last_err = "Unknown Gemini error"
        discovered_tried = False
        idx = 0
        while idx < len(candidates):
            m = candidates[idx]
            idx += 1
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent"
            gen_config: dict[str, Any] = {
                "responseMimeType": "application/json",
                "temperature": 0.1,
                "maxOutputTokens": 2048,
                "thinkingConfig": {"thinkingBudget": 0},
            }
            payload = {
                "contents": [{"parts": [{"text": f"{system_prompt}\n\n{user_prompt}"}]}],
                "generationConfig": gen_config,
            }
            try:
                resp = httpx.post(url, params={"key": gemini_key}, json=payload, timeout=45.0)
                if resp.status_code == 400 and "thinkingConfig" in resp.text:
                    gen_config.pop("thinkingConfig", None)
                    resp = httpx.post(url, params={"key": gemini_key}, json=payload, timeout=45.0)
                if resp.status_code in (404, 503):
                    last_err = f"Gemini ({m}) HTTP {resp.status_code}: {resp.text[:240]}"
                    if idx == len(candidates) and not discovered_tried:
                        discovered_tried = True
                        discovered = _discover_gemini_flash_model(gemini_key)
                        if discovered and discovered not in candidates:
                            candidates.append(discovered)
                    continue
                if resp.status_code >= 400:
                    return None, f"Gemini ({m}) HTTP {resp.status_code}: {resp.text[:300]}"
                _CACHED_GEMINI_MODEL = m
                body = resp.json()
                text = body["candidates"][0]["content"]["parts"][0]["text"]
                return _parse_llm_findings(text), None
            except httpx.HTTPError as exc:
                last_err = f"Gemini ({m}) network error: {exc}"
            except Exception as exc:
                last_err = f"Gemini ({m}) parse error: {exc}"
        return None, last_err

    if openai_key:
        oai_model = model if model.startswith("gpt-") else "gpt-4o-mini"
        try:
            resp = httpx.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {openai_key}"},
                json={
                    "model": oai_model,
                    "temperature": 0.1,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt + '\nReturn JSON: {"findings": [...]}'},
                    ],
                },
                timeout=25.0,
            )
            if resp.status_code >= 400:
                return None, f"OpenAI ({oai_model}) HTTP {resp.status_code}: {resp.text[:300]}"
            content = resp.json()["choices"][0]["message"]["content"]
            return _parse_llm_findings(content), None
        except httpx.HTTPError as exc:
            return None, f"OpenAI ({oai_model}) network error: {exc}"
        except Exception as exc:
            return None, f"OpenAI ({oai_model}) parse error: {exc}"

    return None, "MOCK_LLM=false but neither GEMINI_API_KEY nor OPENAI_API_KEY is configured."


def _extract_python_functions(parsed: list[ParsedLine]) -> list[dict[str, Any]]:
    """Groups added/context Python lines into function blocks with start line and body lines."""
    blocks: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for p in parsed:
        if p["kind"] == "del":
            continue
        code = p["code"]
        m = re.match(r"^\s*(?:async\s+)?def\s+([a-zA-Z_][a-zA-Z0-9_]*)\s*\(", code)
        if m:
            if current:
                blocks.append(current)
            current = {
                "name": m.group(1),
                "start_line": p["line"],
                "lines": [p],
            }
        elif current is not None:
            if code.strip() and not code.startswith((" ", "\t")) and not code.startswith("#"):
                blocks.append(current)
                current = None
            else:
                current["lines"].append(p)
    if current:
        blocks.append(current)
    return blocks


# --- LangGraph Node 1: Understand Diff ---
def understand_diff(state: AgentState) -> dict[str, Any]:
    t0 = time.perf_counter()
    detected_file, parsed = parse_unified_diff(state["diff"])
    filename = state["filename"] or detected_file or "staged_changes.diff"
    language = detect_language(filename, state["diff"])

    added = sum(1 for p in parsed if p["kind"] == "add")
    removed = sum(1 for p in parsed if p["kind"] == "del")
    intent = f"Parsed {language} diff for {filename} (+{added}/-{removed} changed lines)."

    elapsed = max(1, int((time.perf_counter() - t0) * 1000))
    trace = PipelineStepTrace(
        step="understand_diff",
        label="Understand Diff",
        status="done",
        summary=intent,
        duration_ms=elapsed,
    )
    return {
        "filename": filename,
        "language": language,
        "parsed_lines": parsed,
        "intent_summary": intent,
        "steps": [*state["steps"], trace],
    }


# --- LangGraph Node 2: Security Audit (Tenant-Scoped Rules) ---
def security_audit(state: AgentState) -> dict[str, Any]:
    t0 = time.perf_counter()
    findings: list[dict[str, Any]] = []
    error_message = state.get("error_message")
    parsed = state["parsed_lines"]
    added_lines = [p for p in parsed if p["kind"] == "add"]
    deleted_lines = [p for p in parsed if p["kind"] == "del"]

    if state["mode"] == "llm":
        sys_p = (
            "You are a strict security code auditor. Audit the diff ONLY against the provided tenant rules. "
            "Return a JSON array of objects with keys: type ('security'), title, line (int), desc, fix, confidence (0..1)."
        )
        usr_p = f"TENANT RULES:\n{state['rules_md']}\n\nFILE: {state['filename']}\nDIFF:\n{state['diff']}"
        llm_res, llm_err = _call_llm_json(sys_p, usr_p)
        if llm_err:
            elapsed = max(1, int((time.perf_counter() - t0) * 1000))
            return {
                "error_message": llm_err,
                "steps": [
                    *state["steps"],
                    PipelineStepTrace(
                        step="security_audit",
                        label="Security Audit",
                        status="error",
                        summary=llm_err,
                        duration_ms=elapsed,
                    ),
                ],
            }
        if llm_res:
            findings.extend(llm_res)
    else:
        # Deterministic rule-backed analyzer (MOCK_LLM=true)
        # 1. Single-line and multi-line SQL injection detection
        for idx, p in enumerate(added_lines):
            code = p["code"]
            ln = p["line"]
            prev_window = " ".join(
                added_lines[j]["code"] for j in range(max(0, idx - 3), idx + 1)
            )
            has_sql_context = bool(
                re.search(r"\b(SELECT|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|FROM\s+\w+\s+WHERE)\b", prev_window, re.IGNORECASE)
            )
            has_dynamic_interp = bool(
                re.search(r"f[\"'].*\{.+\}.*[\"']", code)
                or (re.search(r"\b(SELECT|INSERT|UPDATE|DELETE|WHERE)\b", code, re.IGNORECASE) and ("+" in code or ".format(" in code or ("%s" in code and "%" in code)))
            )
            if has_sql_context and has_dynamic_interp and not code.lstrip().startswith("#"):
                findings.append(
                    {
                        "type": "security",
                        "title": "SQL Injection Risk",
                        "line": ln,
                        "desc": "User-controlled value is interpolated directly into the SQL query string.",
                        "fix": "Use parameterized placeholders (e.g., cursor.execute('... WHERE col = ?', (value,))).",
                        "confidence": 0.98,
                    }
                )

            # 2. JWT signature verification disabled
            if "verify_signature" in code and "False" in code:
                findings.append(
                    {
                        "type": "security",
                        "title": "JWT Signature Verification Bypassed",
                        "line": ln,
                        "desc": "Decoding JWT with verify_signature=False allows forged session tokens.",
                        "fix": "Pass SECRET_KEY and explicit algorithms=['HS256'] with signature verification enabled.",
                        "confidence": 0.99,
                    }
                )

            # 3. PCI-DSS PAN / Card number logged
            if re.search(r"log\.\w+\(.*(cardNum|card_num|pan|cvv|ssn)", code, re.IGNORECASE):
                findings.append(
                    {
                        "type": "security",
                        "title": "PII / PAN Logged in Plaintext",
                        "line": ln,
                        "desc": "Raw card number or sensitive PII is written directly to application logs.",
                        "fix": "Mask PAN or log only tokenized card_id / last-4 digits.",
                        "confidence": 0.97,
                    }
                )

            # 4. Unverified Webhook HMAC signature
            if "json.Unmarshal" in code and any("ConstructEvent" in d["code"] for d in deleted_lines):
                findings.append(
                    {
                        "type": "security",
                        "title": "Unverified Webhook HMAC Signature",
                        "line": ln,
                        "desc": "Webhook payload is parsed directly without verifying the provider HMAC signature.",
                        "fix": "Restore webhook.ConstructEvent(body, sigHeader, secret) before processing.",
                        "confidence": 0.96,
                    }
                )

            # 5. HIPAA / PHI Anonymization removed
            if any("anonymize(" in d["code"] for d in deleted_lines) and re.search(r"record\s*=\s*payload", code):
                findings.append(
                    {
                        "type": "security",
                        "title": "PHI Anonymization Removed",
                        "line": ln,
                        "desc": "Raw patient record bypasses de-identification before downstream S3 write.",
                        "fix": "Restore anonymize(payload) before uploading patient records to storage.",
                        "confidence": 0.98,
                    }
                )

            # 6. Hardcoded secrets
            if re.search(r"(api_key|secret_key|password)\s*=\s*[\"'][A-Za-z0-9_\-]{12,}[\"']", code, re.IGNORECASE):
                findings.append(
                    {
                        "type": "security",
                        "title": "Hardcoded Credential Detected",
                        "line": ln,
                        "desc": "Secret or API key appears hardcoded directly in source code.",
                        "fix": "Load credentials from environment variables or a secret manager.",
                        "confidence": 0.94,
                    }
                )

        # 7. Auth / Token verification bypass in added Python functions
        for fn in _extract_python_functions(parsed):
            fn_name = fn["name"].lower()
            if any(k in fn_name for k in ("verify", "auth", "session", "admin", "permission", "token")):
                body_lines = fn["lines"][1:]
                body_code = "\n".join(x["code"] for x in body_lines)
                has_return_true = any(re.search(r"\breturn\s+True\b", x["code"]) for x in body_lines)
                has_comparison = bool(
                    re.search(r"(==|!=|compare_digest|check_password|verify_password|jwt\.decode)", body_code)
                )
                if has_return_true and not has_comparison:
                    target_ln = next(
                        (x["line"] for x in reversed(body_lines) if re.search(r"\breturn\s+True\b", x["code"])),
                        fn["start_line"],
                    )
                    findings.append(
                        {
                            "type": "security",
                            "title": "Auth Verification Bypassed",
                            "line": target_ln,
                            "desc": f"Function `{fn['name']}()` returns True without verifying credentials or comparing tokens (fails open).",
                            "fix": "Return False when expected_token is empty and use hmac.compare_digest(provided_token, expected_token).",
                            "confidence": 0.97,
                        }
                    )

        # 8. Removed auth decorators / password checks
        for d in deleted_lines:
            if "@require_scope" in d["code"] or "@login_required" in d["code"]:
                target_ln = next((p["line"] for p in parsed if p["line"] >= d["line"] and p["kind"] != "del"), d["line"])
                findings.append(
                    {
                        "type": "security",
                        "title": "Missing Auth Scope Decorator",
                        "line": target_ln,
                        "desc": "Authorization decorator was removed from a sensitive endpoint.",
                        "fix": "Restore @require_scope('phi:read') before exposing data.",
                        "confidence": 0.96,
                    }
                )
            if "and pwd" in d["code"] and any("if user:" in a["code"] for a in added_lines):
                target_ln = next((a["line"] for a in added_lines if "if user:" in a["code"]), d["line"])
                findings.append(
                    {
                        "type": "error",
                        "title": "Auth Bypass",
                        "line": target_ln,
                        "desc": "Password check was removed from the login condition.",
                        "fix": "Restore password hash verification before querying session tokens.",
                        "confidence": 0.97,
                    }
                )

    elapsed = max(1, int((time.perf_counter() - t0) * 1000))
    trace = PipelineStepTrace(
        step="security_audit",
        label="Security Audit",
        status="done",
        summary=f"Audited against {state['tenant_id']} rules.md ({len(findings)} security/compliance flags).",
        duration_ms=elapsed,
    )
    return {
        "error_message": error_message,
        "raw_findings": [*state["raw_findings"], *findings],
        "steps": [*state["steps"], trace],
    }


# --- LangGraph Node 3: Error Handling & Test Check ---
def error_and_test_check(state: AgentState) -> dict[str, Any]:
    t0 = time.perf_counter()
    if state.get("error_message"):
        return {
            "steps": [
                *state["steps"],
                PipelineStepTrace(
                    step="error_and_test_check",
                    label="Error & Test Check",
                    status="skipped",
                    summary="Skipped due to upstream audit error.",
                    duration_ms=1,
                ),
            ]
        }

    findings: list[dict[str, Any]] = []
    parsed = state["parsed_lines"]
    added_lines = [p for p in parsed if p["kind"] == "add"]
    deleted_lines = [p for p in parsed if p["kind"] == "del"]
    all_code = "\n".join(p["code"] for p in parsed)

    if state["mode"] == "llm":
        sys_p = (
            "You are a reliability and testing code auditor. Identify unhandled exceptions, missing timeouts, "
            "race conditions, unbounded loops, unvalidated financial inputs, and missing unit tests. Avoid cosmetic style nitpicks. "
            "Return JSON array with keys: type ('error'|'test'|'suggestion'), title, line (int), desc, fix, confidence (0..1)."
        )
        usr_p = f"FILE: {state['filename']}\nDIFF:\n{state['diff']}"
        llm_res, llm_err = _call_llm_json(sys_p, usr_p)
        if llm_err:
            elapsed = max(1, int((time.perf_counter() - t0) * 1000))
            return {
                "error_message": llm_err,
                "steps": [
                    *state["steps"],
                    PipelineStepTrace(
                        step="error_and_test_check",
                        label="Error & Test Check",
                        status="error",
                        summary=llm_err,
                        duration_ms=elapsed,
                    ),
                ],
            }
        if llm_res:
            findings.extend(llm_res)
    else:
        fn_blocks = _extract_python_functions(parsed)

        for p in added_lines:
            code = p["code"]
            ln = p["line"]

            # Missing timeout / error handling on Stripe call
            if "stripe.Charge.create" in code and "timeout=" not in code:
                findings.append(
                    {
                        "type": "error",
                        "title": "Uncaught Timeout on Payment Call",
                        "line": ln,
                        "desc": "Stripe charge call dropped timeout configuration and lacks exception handling.",
                        "fix": "Specify timeout=5 and wrap stripe.Charge.create in try/except stripe.error.StripeError.",
                        "confidence": 0.93,
                    }
                )

            # General external HTTP/API calls missing timeout or try/except
            if (
                re.search(r"(urllib\.request\.urlopen|requests\.(get|post|put|delete|patch|request)|httpx\.(get|post|put|delete))\s*\(", code)
                and not code.lstrip().startswith("#")
            ):
                enclosing = next((b for b in fn_blocks if any(x["line"] == ln for x in b["lines"])), None)
                block_text = "\n".join(x["code"] for x in enclosing["lines"]) if enclosing else all_code
                missing_timeout = "timeout=" not in code
                missing_try = "try:" not in block_text or "except" not in block_text
                if missing_timeout or missing_try:
                    is_urlopen = "urlopen" in code
                    findings.append(
                        {
                            "type": "error",
                            "title": "Missing Error Handling, Timeout & URL Scheme Validation",
                            "line": ln,
                            "desc": (
                                "urllib.request.urlopen() runs without URL scheme validation (SSRF/file:// risk), timeout, or try/except around network/JSON failures."
                                if is_urlopen
                                else "External HTTP request runs without a timeout or try/except around network and JSON parsing failures."
                            ),
                            "fix": "Validate api_url starts with https://, pass timeout=10, and wrap the call + json.loads() in try/except (URLError, TimeoutError, json.JSONDecodeError).",
                            "confidence": 0.94,
                        }
                    )

            # Double-spend race condition (MeridianPay)
            if "GetBalance(" in code and any("BeginSerialTx" in d["code"] for d in deleted_lines):
                findings.append(
                    {
                        "type": "error",
                        "title": "Double-Spend Race Condition",
                        "line": ln,
                        "desc": "Balance check and debit execute outside a serializable transaction lock.",
                        "fix": "Wrap balance read and debit inside BeginSerialTx / SELECT ... FOR UPDATE.",
                        "confidence": 0.96,
                    }
                )

            # Unbounded memory growth in loop (KestrelBio)
            if "while True:" in code and any(".append(" in a["code"] for a in added_lines):
                findings.append(
                    {
                        "type": "error",
                        "title": "Unbounded Array Growth in Loop",
                        "line": ln,
                        "desc": "Appending stream reads in an unbounded while True loop risks OOM crashes.",
                        "fix": "Process genomic reads in bounded batches via chunked(stream, 1000).",
                        "confidence": 0.94,
                    }
                )

            # Unchecked S3 upload returning True unconditionally
            if "return True" in code and "s3.put_object" in all_code and "except" not in all_code:
                s3_ln = next((x["line"] for x in parsed if "s3.put_object" in x["code"]), ln)
                findings.append(
                    {
                        "type": "error",
                        "title": "Unchecked S3 Response",
                        "line": s3_ln,
                        "desc": "S3 upload exceptions are unhandled and the function unconditionally returns True.",
                        "fix": "Wrap s3.put_object in try/except ClientError and return verified status.",
                        "confidence": 0.91,
                    }
                )

        # Unvalidated financial / ledger amount detection
        for fn in fn_blocks:
            fn_name = fn["name"].lower()
            block_text = "\n".join(x["code"] for x in fn["lines"])
            if any(k in fn_name for k in ("ledger", "payment", "transfer", "deposit", "withdraw", "invoice", "charge")):
                uses_amount = bool(re.search(r"\bamount\b", block_text))
                has_validation = bool(
                    re.search(r"(amount\s*<=|amount\s*<|isinstance\s*\(\s*amount|Decimal\s*\(|ValueError|TypeError|raise\s+)", block_text)
                )
                if uses_amount and not has_validation:
                    amt_ln = next(
                        (x["line"] for x in fn["lines"] if '"amount"' in x["code"] or "'amount'" in x["code"] or "amount:" in x["code"]),
                        fn["start_line"],
                    )
                    findings.append(
                        {
                            "type": "test",
                            "title": "Unvalidated Ledger Amount & Missing Validation Test",
                            "line": amt_ln,
                            "desc": f"Function `{fn['name']}()` records raw user-supplied `amount` without type, NaN/None, or positive-value validation.",
                            "fix": "Validate `amount` as a finite positive Decimal/float (raise ValueError if <= 0 or non-numeric) and add unit tests.",
                            "confidence": 0.91,
                        }
                    )

        # Missing Idempotency Key suggestion on ledger transfer
        if "func Transfer(" in all_code and "idempotency" not in all_code.lower():
            fn_ln = next((x["line"] for x in parsed if "func Transfer(" in x["code"]), 1)
            findings.append(
                {
                    "type": "suggestion",
                    "title": "Missing Idempotency Key",
                    "line": fn_ln,
                    "desc": "Network retries could duplicate ledger debits without an idempotency guard.",
                    "fix": "Require an idempotency_key parameter or header per transfer.",
                    "confidence": 0.84,
                }
            )

        # Missing unit test check for critical auth / clinical ingestion edits
        if "def login(" in all_code and len(state["raw_findings"]) > 0:
            fn_ln = next((x["line"] for x in parsed if "def login(" in x["code"]), 1)
            findings.append(
                {
                    "type": "test",
                    "title": "Missing Unit Test",
                    "line": fn_ln,
                    "desc": "No regression test covers empty or malformed password inputs.",
                    "fix": "Add pytest case asserting 401 on missing credentials.",
                    "confidence": 0.85,
                }
            )
        elif "def ingest_patient(" in all_code and len(state["raw_findings"]) > 0:
            fn_ln = next((x["line"] for x in parsed if "def ingest_patient(" in x["code"]), 1)
            findings.append(
                {
                    "type": "test",
                    "title": "No Schema Validation Test",
                    "line": fn_ln,
                    "desc": "Missing contract test for required FHIR R4 identifiers.",
                    "fix": "Add Pydantic model validation and unit test coverage.",
                    "confidence": 0.83,
                }
            )

    elapsed = max(1, int((time.perf_counter() - t0) * 1000))
    trace = PipelineStepTrace(
        step="error_and_test_check",
        label="Error & Test Check",
        status="done",
        summary=f"Checked exception paths, validation, concurrency, and tests ({len(findings)} items).",
        duration_ms=elapsed,
    )
    return {
        "raw_findings": [*state["raw_findings"], *findings],
        "steps": [*state["steps"], trace],
    }


# --- LangGraph Node 4: Synthesize & Filter (False-Alarm Suppression) ---
def synthesize_and_filter(state: AgentState) -> dict[str, Any]:
    t0 = time.perf_counter()
    if state.get("error_message"):
        return {
            "final_findings": [],
            "steps": [
                *state["steps"],
                PipelineStepTrace(
                    step="synthesize_and_filter",
                    label="Final Synthesis",
                    status="error",
                    summary=f"Audit failed: {state['error_message']}",
                    duration_ms=1,
                ),
            ],
        }

    seen: set[tuple[int, str]] = set()
    kept: list[Finding] = []
    dropped = 0

    for item in state["raw_findings"]:
        conf = float(item.get("confidence", 0.0))
        if conf < 0.65:
            dropped += 1
            continue
        key = (int(item.get("line", 1)), str(item.get("title", "")).strip().lower())
        if key in seen:
            continue
        seen.add(key)
        kept.append(
            Finding(
                type=item.get("type", "suggestion"),
                title=item.get("title", "Code Review Finding"),
                line=max(1, int(item.get("line", 1))),
                desc=item.get("desc", ""),
                fix=item.get("fix", ""),
                confidence=round(conf, 2),
            )
        )

    order = {"security": 0, "error": 1, "test": 2, "suggestion": 3}
    kept.sort(key=lambda f: (order.get(f.type, 9), f.line))

    elapsed = max(1, int((time.perf_counter() - t0) * 1000))
    trace = PipelineStepTrace(
        step="synthesize_and_filter",
        label="Final Synthesis",
        status="done",
        summary=f"Synthesized {len(kept)} high-signal findings (filtered {dropped} low-confidence nitpicks).",
        duration_ms=elapsed,
    )
    return {
        "final_findings": kept,
        "steps": [*state["steps"], trace],
    }


def _build_graph():
    builder = StateGraph(AgentState)
    builder.add_node("understand_diff", understand_diff)
    builder.add_node("security_audit", security_audit)
    builder.add_node("error_and_test_check", error_and_test_check)
    builder.add_node("synthesize_and_filter", synthesize_and_filter)

    builder.set_entry_point("understand_diff")
    builder.add_edge("understand_diff", "security_audit")
    builder.add_edge("security_audit", "error_and_test_check")
    builder.add_edge("error_and_test_check", "synthesize_and_filter")
    builder.add_edge("synthesize_and_filter", END)
    return builder.compile()


AUDIT_GRAPH = _build_graph()


def run_audit_pipeline(tenant_id: str, diff: str, filename: str | None = None, record: bool = True) -> AuditResult:
    t0 = time.perf_counter()
    rules_md = load_tenant_rules(tenant_id)
    mode = "mock" if is_mock_mode() else "llm"

    initial_state: AgentState = {
        "tenant_id": tenant_id,
        "diff": diff,
        "filename": filename or "",
        "rules_md": rules_md,
        "language": "text",
        "parsed_lines": [],
        "intent_summary": "",
        "raw_findings": [],
        "final_findings": [],
        "steps": [],
        "mode": mode,
        "error_message": None,
    }

    final_state = AUDIT_GRAPH.invoke(initial_state)
    total_ms = max(1, int((time.perf_counter() - t0) * 1000))
    err = final_state.get("error_message")

    result = AuditResult(
        status="error" if err else "ok",
        error_message=err,
        tenant_id=tenant_id,
        filename=final_state["filename"],
        language=final_state["language"],
        intent_summary=final_state["intent_summary"],
        mode=mode,
        latency_ms=total_ms,
        steps=final_state["steps"],
        findings=final_state["final_findings"],
    )

    if record:
        record_tenant_history(
            tenant_id,
            {
                "filename": result.filename,
                "finding_count": len(result.findings),
                "latency_ms": result.latency_ms,
                "mode": result.mode,
                "status": result.status,
            },
        )
    return result
