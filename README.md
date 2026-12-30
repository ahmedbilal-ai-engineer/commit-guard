# CommitGuard — Multi-Tenant Pre-Push Agentic Code Reviewer

**CommitGuard** is a white-label, multi-tenant AI code review platform that intercepts SQL injections, auth bypasses, PII/PHI leaks, race conditions, and missing unit tests directly on `git diff` — before code ever reaches production.

Built with **Next.js (App Router) + TypeScript + Tailwind CSS + Framer Motion** on the frontend, and **FastAPI + LangGraph** on the backend.

---

## Why CommitGuard?

Standard linters miss semantic bugs (like removing a password check or dropping a database transaction lock), while generic LLM code reviewers flood PRs with cosmetic nitpicks and false alarms. CommitGuard solves both with:

1. **A 4-Step LangGraph Pipeline** that separates diff parsing, tenant-specific security auditing, error/test verification, and false-alarm suppression.
2. **Real-World Precision & Recall Benchmarking** so teams can quantitatively measure **Actual Bugs Caught (TP)** vs. **False Alarms Raised (FP)**.
3. **Strict Multi-Tenant White-Label Isolation** — every tenant gets its own visual identity (CSS tokens, typography, SVG emblem), private `rules.md`, private `benchmarks.json`, and partitioned review history.

---

## 4-Step LangGraph Pipeline

```text
git diff ─▶ [1. understand_diff] ─▶ [2. security_audit] ─▶ [3. error_and_test_check] ─▶ [4. synthesize_and_filter] ─▶ Structured JSON
```

1. **`understand_diff`**: Parses unified diff hunks, tracks exact line numbers, detects language, and summarizes intent.
2. **`security_audit`**: Evaluates changes strictly against the active tenant's private `tenants/<tenant_id>/rules.md`.
3. **`error_and_test_check`**: Flags unhandled exceptions, missing network timeouts, double-spend races, and missing regression tests.
4. **`synthesize_and_filter`**: Deduplicates findings and drops low-confidence nitpicks (`confidence < 0.65`) to keep false alarms near zero.

---

## Strict Multi-Tenant Isolation

There is **no public company/theme switcher** in the UI. The active tenant is resolved strictly via `TENANT_ID` / `NEXT_PUBLIC_TENANT_ID` (or `X-Tenant-ID` on API requests):

| Tenant ID | Brand | Theme | Domain Ruleset (`rules.md`) |
| :--- | :--- | :--- | :--- |
| `commitguard` *(default)* | **CommitGuard** | Warm Slate & Vermilion (Light) | SQL injection, auth bypass, missing error handling, unit tests |
| `meridianpay` | **MeridianPay** | Obsidian & Brass (Dark) | PCI-DSS PAN log leaks, double-spend races, webhook HMAC, idempotency |
| `kestrelbio` | **KestrelBio** | Graphite & Blueprint (Light) | HIPAA/PHI anonymization, S3 error safety, clinical auth scopes, FHIR |

### Rebrand for a New Client in Under 60 Seconds

1. Copy `tenants/commitguard/` to `tenants/acme/` (or `tenants/_private/acme/` — `_private/` is gitignored so real client data is never committed).
2. Edit `tenants/acme/brand.json` (colors, fonts, copy), `logo.svg`, `rules.md`, and `benchmarks.json`.
3. Set `TENANT_ID=acme` (backend) and `NEXT_PUBLIC_TENANT_ID=acme` (frontend), then restart.

---

## Repository Structure

```text
commit-guard/
├── frontend/                   # Next.js 15 (App Router) + TypeScript + Tailwind + Framer Motion
├── backend/                    # FastAPI + LangGraph 4-step pipeline + Benchmark engine + GitHub webhook
├── tenants/
│   ├── commitguard/            # Default public demo tenant
│   ├── meridianpay/            # Isolated fintech tenant
│   ├── kestrelbio/             # Isolated clinical/biotech tenant
│   └── _private/               # Gitignored folder for real client configs
├── cli/
│   └── pre-push.sh             # Copyable .git/hooks/pre-push script
├── postman/
│   └── commit-guard.postman_collection.json
└── README.md
```

---

## Local Setup (Windows 11 / macOS / Linux)

### 1. Backend (FastAPI + LangGraph)

**Windows (PowerShell):**
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --port 8000
```

**macOS / Linux:**
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --port 8000
```

> By default, `MOCK_LLM=true` runs the deterministic rule-backed analyzer so local demos and tests work out of the box without any API key. To enable live LLM reasoning, set `MOCK_LLM=false` and add `GEMINI_API_KEY` or `OPENAI_API_KEY` in `backend/.env`.

### 2. Frontend (Next.js)

```powershell
cd frontend
npm install
copy .env.example .env.local
npm run dev
```

Open `http://localhost:3000`.

### 3. Switch Active Tenant Locally

Set `NEXT_PUBLIC_TENANT_ID=meridianpay` (or `kestrelbio`) in `frontend/.env.local` and `TENANT_ID=meridianpay` in `backend/.env`, then restart both servers.

---

## API Endpoints & Postman Testing

Import `postman/commit-guard.postman_collection.json` into Postman to verify:
- `GET /health` — Service health & active tenant
- `GET /v1/tenant/config` — Tenant-isolated brand config & sample diffs
- `POST /v1/audit` — 4-step LangGraph diff audit
- `POST /v1/audit/stream` — SSE stream of each pipeline stage
- `POST /v1/benchmark/run` — Precision, Recall, TP, FP evaluation suite
- `POST /v1/webhooks/github` — GitHub PR diff fetch + structured inline review comments
