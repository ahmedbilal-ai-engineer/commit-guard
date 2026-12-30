"use client";

import { useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  connectTenantRepoApi,
  getApiBaseUrl,
  type ConnectedRepo,
  type TenantBrand,
} from "@/config/tenant";

interface ConnectRepoModalProps {
  open: boolean;
  brand: TenantBrand;
  repos: ConnectedRepo[];
  activeRepo: ConnectedRepo | null;
  onSelectRepo: (repo: ConnectedRepo) => void;
  onRepoConnected: (repo: ConnectedRepo) => void;
  onClose: () => void;
}

type SetupTab = "pre-commit" | "webhook";

export function ConnectRepoModal({
  open,
  brand,
  repos,
  activeRepo,
  onSelectRepo,
  onRepoConnected,
  onClose,
}: ConnectRepoModalProps) {
  const [repoUrl, setRepoUrl] = useState("https://github.com/ahmedbilal-ai-engineer/commit-guard");
  const [branch, setBranch] = useState("main");
  const [token, setToken] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [setupTab, setSetupTab] = useState<SetupTab>("pre-commit");
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const apiUrl = getApiBaseUrl();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSaving(true);
    try {
      const { repo } = await connectTenantRepoApi(repoUrl, branch, token);
      setToken("");
      onRepoConnected(repo);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to connect repository.");
    } finally {
      setSaving(false);
    }
  };

  const copyText = async (key: string, text: string) => {
    await navigator.clipboard.writeText(text);
    setCopiedKey(key);
    setTimeout(() => setCopiedKey(null), 1500);
  };

  const oneLineInstall = `COMMITGUARD_API_URL="${apiUrl}" COMMITGUARD_TENANT_ID="${brand.header_id}" curl -sfL https://raw.githubusercontent.com/ahmedbilal-ai-engineer/commit-guard/main/cli/pre-commit.sh -o .git/hooks/pre-commit && chmod +x .git/hooks/pre-commit`;

  const localCopyCmd = `cp cli/pre-commit.sh .git/hooks/pre-commit && chmod +x .git/hooks/pre-commit\nexport COMMITGUARD_API_URL="${apiUrl}"\nexport COMMITGUARD_TENANT_ID="${brand.header_id}"`;

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          onClick={(e) => {
            if (e.target === e.currentTarget) onClose();
          }}
          className="fixed inset-0 z-50 bg-black/55 flex items-center justify-center p-4 overflow-y-auto"
        >
          <motion.div
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 8 }}
            transition={{ duration: 0.2 }}
            className="w-full max-w-[700px] bg-surface border border-borderSubtle p-6 my-8"
          >
            <div className="flex items-center justify-between mb-3">
              <div>
                <h3 className="font-display text-lg font-bold text-textPrimary m-0">
                  Connect GitHub Repository
                </h3>
                <p className="font-mono text-[0.72rem] text-textMuted m-0 mt-0.5 uppercase tracking-wider">
                  Scoped strictly to {brand.header_id}
                </p>
              </div>
              <button
                type="button"
                onClick={onClose}
                className="bg-transparent border border-borderSubtle text-textPrimary px-2.5 py-1 font-mono text-xs cursor-pointer"
              >
                Close
              </button>
            </div>

            <form onSubmit={handleSubmit} className="grid grid-cols-1 md:grid-cols-12 gap-3 mb-5 pb-5 border-b border-borderSubtle">
              <div className="md:col-span-8">
                <label className="block font-mono text-[0.7rem] uppercase tracking-wider text-textMuted mb-1">
                  GitHub Repository URL
                </label>
                <input
                  type="url"
                  required
                  value={repoUrl}
                  onChange={(e) => setRepoUrl(e.target.value)}
                  placeholder="https://github.com/owner/repo"
                  className="w-full font-mono text-xs px-3 py-2.5 bg-canvas border border-borderSubtle text-textPrimary focus:outline-none focus:border-accent"
                />
              </div>

              <div className="md:col-span-4">
                <label className="block font-mono text-[0.7rem] uppercase tracking-wider text-textMuted mb-1">
                  Default Branch
                </label>
                <input
                  type="text"
                  value={branch}
                  onChange={(e) => setBranch(e.target.value)}
                  placeholder="main"
                  className="w-full font-mono text-xs px-3 py-2.5 bg-canvas border border-borderSubtle text-textPrimary focus:outline-none focus:border-accent"
                />
              </div>

              <div className="md:col-span-8">
                <label className="block font-mono text-[0.7rem] uppercase tracking-wider text-textMuted mb-1">
                  GitHub PAT (Optional — private repos only, never exposed)
                </label>
                <input
                  type="password"
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                  placeholder="ghp_••••••••••••••••••••"
                  className="w-full font-mono text-xs px-3 py-2.5 bg-canvas border border-borderSubtle text-textPrimary focus:outline-none focus:border-accent"
                />
              </div>

              <div className="md:col-span-4 flex items-end">
                <button
                  type="submit"
                  disabled={saving}
                  className="chamfer-sm w-full font-mono text-xs font-semibold uppercase tracking-wider px-4 py-2.5 bg-accent text-accentInk border border-accent cursor-pointer disabled:opacity-60"
                >
                  {saving ? "Connecting..." : "Save Repository"}
                </button>
              </div>

              {error && (
                <div className="md:col-span-12 font-mono text-xs text-danger">
                  {error}
                </div>
              )}
            </form>

            {repos.length > 0 && (
              <div className="mb-5">
                <div className="font-mono text-[0.7rem] uppercase tracking-wider text-textMuted mb-2">
                  Connected Repositories ({repos.length})
                </div>
                <div className="flex flex-wrap gap-2">
                  {repos.map((r) => (
                    <button
                      key={r.id}
                      type="button"
                      onClick={() => onSelectRepo(r)}
                      className={`font-mono text-xs px-3 py-1.5 border cursor-pointer transition-colors ${
                        activeRepo?.id === r.id
                          ? "bg-canvas border-accent text-textPrimary"
                          : "bg-surface border-borderSubtle text-textMuted hover:text-textPrimary"
                      }`}
                    >
                      {r.full_name} · {r.branch}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {/* Setup Tabs */}
            <div className="flex gap-2 mb-3">
              <button
                type="button"
                onClick={() => setSetupTab("pre-commit")}
                className={`font-mono text-xs uppercase tracking-wider px-3.5 py-2 border cursor-pointer ${
                  setupTab === "pre-commit"
                    ? "bg-canvas border-accent text-textPrimary"
                    : "bg-surface border-borderSubtle text-textMuted"
                }`}
              >
                Pre-Commit Live Bridge (Local)
              </button>
              <button
                type="button"
                onClick={() => setSetupTab("webhook")}
                className={`font-mono text-xs uppercase tracking-wider px-3.5 py-2 border cursor-pointer ${
                  setupTab === "webhook"
                    ? "bg-canvas border-accent text-textPrimary"
                    : "bg-surface border-borderSubtle text-textMuted"
                }`}
              >
                GitHub Webhook (Cloud)
              </button>
            </div>

            {setupTab === "pre-commit" && (
              <div className="bg-canvas border border-borderSubtle p-4">
                <p className="text-xs text-textMuted mt-0 mb-2.5 leading-relaxed">
                  Install <code className="font-mono text-textPrimary">.git/hooks/pre-commit</code> so{" "}
                  <code className="font-mono text-textPrimary">git commit</code> pauses, streams your staged diff live into this open{" "}
                  <strong className="text-textPrimary">Live Review Studio</strong> tab via SSE, and blocks commits with critical security findings.
                </p>

                <div className="font-mono text-[0.7rem] uppercase tracking-wider text-textMuted mb-1">
                  One-Line Remote Install
                </div>
                <pre className="bg-surface border border-borderSubtle p-3 font-mono text-[0.72rem] overflow-x-auto text-textPrimary mb-2.5">
                  {oneLineInstall}
                </pre>
                <div className="flex flex-wrap gap-2 mb-3">
                  <button
                    type="button"
                    onClick={() => void copyText("oneline", oneLineInstall)}
                    className="font-mono text-xs uppercase tracking-wider px-3.5 py-2 bg-surface text-textPrimary border border-borderSubtle cursor-pointer hover:border-accent"
                  >
                    {copiedKey === "oneline" ? "Copied" : "Copy Install Command"}
                  </button>
                  <button
                    type="button"
                    onClick={() => void copyText("local", localCopyCmd)}
                    className="font-mono text-xs uppercase tracking-wider px-3.5 py-2 bg-surface text-textMuted border border-borderSubtle cursor-pointer hover:text-textPrimary"
                  >
                    {copiedKey === "local" ? "Copied Local Setup" : "Copy Local Monorepo Setup"}
                  </button>
                </div>
              </div>
            )}

            {setupTab === "webhook" && (
              <div className="bg-canvas border border-borderSubtle p-4">
                <p className="text-xs text-textMuted mt-0 mb-3 leading-relaxed">
                  In GitHub (<strong className="text-textPrimary">Settings → Webhooks → Add webhook</strong>), configure{" "}
                  <code className="font-mono text-textPrimary">application/json</code> for <strong className="text-textPrimary">Pull requests</strong> &amp; <strong className="text-textPrimary">Pushes</strong>. Incoming diffs will audit and update this tab live.
                </p>

                <div className="grid grid-cols-1 gap-2.5">
                  <div>
                    <div className="font-mono text-[0.7rem] uppercase tracking-wider text-textMuted mb-1">
                      Payload URL
                    </div>
                    <div className="flex items-center gap-2">
                      <code className="flex-1 bg-surface border border-borderSubtle px-3 py-2 font-mono text-xs text-textPrimary overflow-x-auto">
                        {activeRepo?.webhook_url || `${apiUrl}/v1/webhooks/github?tenant_id=${brand.tenant_id}`}
                      </code>
                      <button
                        type="button"
                        onClick={() =>
                          void copyText("whurl", activeRepo?.webhook_url || `${apiUrl}/v1/webhooks/github?tenant_id=${brand.tenant_id}`)
                        }
                        className="font-mono text-xs uppercase px-3 py-2 bg-surface border border-borderSubtle text-textPrimary cursor-pointer"
                      >
                        {copiedKey === "whurl" ? "Copied" : "Copy"}
                      </button>
                    </div>
                  </div>

                  <div>
                    <div className="font-mono text-[0.7rem] uppercase tracking-wider text-textMuted mb-1">
                      Webhook Secret
                    </div>
                    <div className="flex items-center gap-2">
                      <code className="flex-1 bg-surface border border-borderSubtle px-3 py-2 font-mono text-xs text-textPrimary overflow-x-auto">
                        {activeRepo?.webhook_secret || "Save a repository above to generate a secret"}
                      </code>
                      {activeRepo?.webhook_secret && (
                        <button
                          type="button"
                          onClick={() => void copyText("whsec", activeRepo.webhook_secret)}
                          className="font-mono text-xs uppercase px-3 py-2 bg-surface border border-borderSubtle text-textPrimary cursor-pointer"
                        >
                          {copiedKey === "whsec" ? "Copied" : "Copy"}
                        </button>
                      )}
                    </div>
                  </div>

                  <div>
                    <div className="font-mono text-[0.7rem] uppercase tracking-wider text-textMuted mb-1">
                      Required Tenant Header
                    </div>
                    <code className="block bg-surface border border-borderSubtle px-3 py-2 font-mono text-xs text-textPrimary">
                      X-Tenant-ID: {brand.header_id}
                    </code>
                  </div>
                </div>
              </div>
            )}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
