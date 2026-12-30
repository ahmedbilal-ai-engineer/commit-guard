#!/usr/bin/env bash
# CommitGuard Pre-Commit Live Bridge Hook
# Copy to .git/hooks/pre-commit and run: chmod +x .git/hooks/pre-commit
# Streams staged git diff to your open CommitGuard Live Review Studio tab before committing.

set -euo pipefail

API_URL="${COMMITGUARD_API_URL:-http://localhost:8000}"
TENANT_ID="${COMMITGUARD_TENANT_ID:-tenant-commitguard}"
REPO_URL=$(git config --get remote.origin.url 2>/dev/null || echo "")

DIFF=$(git diff --cached)
if [ -z "$DIFF" ]; then
  exit 0
fi

FIRST_FILE=$(git diff --cached --name-only | head -n 1)

echo "[CommitGuard] Streaming staged diff (${FIRST_FILE:-staged}) to Live Review Studio (${TENANT_ID})..."

PAYLOAD=$(python3 -c '
import json, sys
diff = sys.stdin.read()
print(json.dumps({
    "diff": diff,
    "filename": sys.argv[1] or None,
    "repo_url": sys.argv[2] or None,
    "source": "pre-commit"
}))
' "$FIRST_FILE" "$REPO_URL" <<< "$DIFF")

RESPONSE=$(curl -sf -X POST "${API_URL}/v1/audit" \
  -H "X-Tenant-ID: ${TENANT_ID}" \
  -H "Content-Type: application/json" \
  -d "$PAYLOAD")

python3 -c '
import json, sys
data = json.loads(sys.stdin.read())
findings = data.get("findings", [])
sec_count = 0
print(f"\n[CommitGuard] {len(findings)} finding(s) in {data.get(\"filename\")} ({data.get(\"latency_ms\")}ms):")
for f in findings:
    t = f.get("type", "info").upper()
    if t == "SECURITY":
        sec_count += 1
    print(f"  - [{t}] Line {f.get(\"line\")}: {f.get(\"title\")}")
    print(f"      {f.get(\"desc\")}")
    print(f"      Fix: {f.get(\"fix\")}")
if sec_count > 0:
    print(f"\n[CommitGuard] COMMIT BLOCKED: {sec_count} critical security finding(s) detected.")
    sys.exit(1)
print("\n[CommitGuard] Passed 4-step pre-commit audit. Proceeding with commit.")
' <<< "$RESPONSE"
