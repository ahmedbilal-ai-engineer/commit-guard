#!/bin/sh
# CommitGuard Pre-Commit Live Bridge Hook
# Copy to .git/hooks/pre-commit and run: chmod +x .git/hooks/pre-commit
# Streams staged git diff to your open CommitGuard Live Review Studio tab before committing.

set -eu

API_URL="${COMMITGUARD_API_URL:-https://commit-guard-api.vercel.app}"
TENANT_ID="${COMMITGUARD_TENANT_ID:-tenant-commitguard}"
REPO_URL=$(git config --get remote.origin.url 2>/dev/null || echo "")

DIFF=$(git diff --cached)
if [ -z "$DIFF" ]; then
  exit 0
fi

FIRST_FILE=$(git diff --cached --name-only | head -n 1)

PYTHON_BIN=$(command -v python || command -v python3 || true)
if [ -z "$PYTHON_BIN" ]; then
  echo "[CommitGuard] Error: python/python3 not found in PATH."
  exit 1
fi

echo "[CommitGuard] Auditing staged diff (${FIRST_FILE:-staged}) via ${API_URL} (${TENANT_ID})..."

PAYLOAD=$(printf '%s' "$DIFF" | "$PYTHON_BIN" -c '
import json, sys
diff = sys.stdin.read()
print(json.dumps({
    "diff": diff,
    "filename": sys.argv[1] or None,
    "repo_url": sys.argv[2] or None,
    "source": "pre-commit"
}))
' "$FIRST_FILE" "$REPO_URL")

RESPONSE=$(printf '%s' "$PAYLOAD" | curl -sf -X POST "${API_URL}/v1/audit" \
  -H "X-Tenant-ID: ${TENANT_ID}" \
  -H "Content-Type: application/json" \
  -d @-)

printf '%s' "$RESPONSE" | "$PYTHON_BIN" -c '
import json, sys
data = json.loads(sys.stdin.read())
findings = data.get("findings", [])
sec_count = 0
fname = data.get("filename")
lat = data.get("latency_ms")
print(f"\n[CommitGuard] {len(findings)} finding(s) in {fname} ({lat}ms):")
for f in findings:
    t = f.get("type", "info").upper()
    if t == "SECURITY":
        sec_count += 1
    ln = f.get("line")
    title = f.get("title")
    desc = f.get("desc")
    fix = f.get("fix")
    print(f"  - [{t}] Line {ln}: {title}")
    print(f"      {desc}")
    print(f"      Fix: {fix}")
if sec_count > 0:
    print(f"\n[CommitGuard] COMMIT BLOCKED: {sec_count} critical security finding(s) detected.")
    sys.exit(1)
print("\n[CommitGuard] Passed 4-step pre-commit audit. Proceeding with commit.")
'
