#!/usr/bin/env bash
# CommitGuard Pre-Push Hook
# Copy to .git/hooks/pre-push and run: chmod +x .git/hooks/pre-push

set -euo pipefail

API_URL="${COMMITGUARD_API_URL:-http://localhost:8000}"
TENANT_ID="${COMMITGUARD_TENANT_ID:-tenant-commitguard}"

DIFF=$(git diff --cached)
if [ -z "$DIFF" ]; then
  DIFF=$(git diff HEAD~1..HEAD 2>/dev/null || true)
fi

if [ -z "$DIFF" ]; then
  echo "[CommitGuard] No diff detected. Proceeding with push."
  exit 0
fi

echo "[CommitGuard] Auditing diff for tenant: ${TENANT_ID}..."

PAYLOAD=$(python3 -c 'import json, sys; print(json.dumps({"diff": sys.stdin.read()}))' <<< "$DIFF")

RESPONSE=$(curl -sf -X POST "${API_URL}/v1/audit" \
  -H "X-Tenant-ID: ${TENANT_ID}" \
  -H "Content-Type: application/json" \
  -d "$PAYLOAD")

FINDINGS=$(python3 -c 'import json, sys; d = json.loads(sys.stdin.read()); print(len([f for f in d.get("findings", []) if f.get("type") == "security"]))' <<< "$RESPONSE")

if [ "$FINDINGS" -gt 0 ]; then
  echo "[CommitGuard] BLOCKED: ${FINDINGS} critical security finding(s) detected."
  echo "$RESPONSE"
  exit 1
fi

echo "[CommitGuard] Passed 4-step audit. Push allowed."
exit 0
