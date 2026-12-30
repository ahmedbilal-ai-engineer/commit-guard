"use client";

import { useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import type { TenantBrand } from "@/config/tenant";
import { getApiBaseUrl } from "@/config/tenant";

interface HookModalProps {
  open: boolean;
  brand: TenantBrand;
  onClose: () => void;
}

export function HookModal({ open, brand, onClose }: HookModalProps) {
  const [copied, setCopied] = useState(false);

  const apiUrl = getApiBaseUrl();
  const extraHeaders = Object.entries(brand.extra_headers || {})
    .map(([k, v]) => `  -H "${k}: ${v}" \\`)
    .join("\n");

  const hookScript = `#!/usr/bin/env bash
set -euo pipefail

DIFF=$(git diff --cached)
if [ -z "$DIFF" ]; then
  exit 0
fi

curl -sf -X POST "${apiUrl}${brand.hook_endpoint}" \\
  -H "X-Tenant-ID: ${brand.header_id}" \\
${extraHeaders ? extraHeaders + "\n" : ""}  -H "Content-Type: application/json" \\
  -d "{\\"diff\\": $(jq -Rs . <<< "$DIFF")}" || exit 1`;

  const handleCopy = async () => {
    await navigator.clipboard.writeText(hookScript);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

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
          className="fixed inset-0 z-50 bg-black/55 flex items-center justify-center p-5"
        >
          <motion.div
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 8 }}
            transition={{ duration: 0.2 }}
            className="w-full max-w-[620px] bg-surface border border-borderSubtle p-6"
          >
            <div className="flex items-center justify-between mb-3">
              <h3 className="font-display text-lg font-bold text-textPrimary m-0">
                {brand.name} Local Pre-Push Hook
              </h3>
              <button
                type="button"
                onClick={onClose}
                className="bg-transparent border border-borderSubtle text-textPrimary px-2.5 py-1 font-mono text-xs cursor-pointer"
              >
                Close
              </button>
            </div>

            <p className="text-sm text-textMuted mt-0 mb-3">
              Save this script to <code className="font-mono text-textPrimary">.git/hooks/pre-push</code>{" "}
              to run the isolated <strong className="text-textPrimary">{brand.header_id}</strong> agent
              before pushing code.
            </p>

            <pre className="bg-canvas border border-borderSubtle p-3.5 font-mono text-xs overflow-x-auto leading-relaxed text-textPrimary mb-4">
              {hookScript}
            </pre>

            <button
              type="button"
              onClick={handleCopy}
              className="font-mono text-xs uppercase tracking-wider px-5 py-3 bg-surface text-textPrimary border border-borderSubtle cursor-pointer hover:border-accent transition-colors"
            >
              {copied ? "Copied to Clipboard" : "Copy Hook Script"}
            </button>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
