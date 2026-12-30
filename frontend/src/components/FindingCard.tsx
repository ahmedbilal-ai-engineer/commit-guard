"use client";

import { motion } from "framer-motion";
import type { Finding } from "@/config/tenant";

interface FindingCardProps {
  finding: Finding;
  index: number;
  active: boolean;
  onSelect: (line: number) => void;
}

const BORDER_MAP: Record<Finding["type"], string> = {
  security: "border-l-danger",
  error: "border-l-warn",
  test: "border-l-info",
  suggestion: "border-l-accent",
};

const DOT_MAP: Record<Finding["type"], string> = {
  security: "bg-danger",
  error: "bg-warn",
  test: "bg-info",
  suggestion: "bg-accent",
};

export function FindingCard({ finding, index, active, onSelect }: FindingCardProps) {
  return (
    <motion.button
      type="button"
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3, delay: index * 0.08, ease: [0.16, 1, 0.3, 1] }}
      whileHover={{ x: 2 }}
      onClick={() => onSelect(finding.line)}
      className={`w-full text-left border border-borderSubtle border-l-[3px] px-3.5 py-3 bg-canvas transition-colors ${
        BORDER_MAP[finding.type]
      } ${active ? "ring-1 ring-accent" : ""}`}
    >
      <div className="flex items-center justify-between gap-2 mb-1.5">
        <span className="inline-flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-textPrimary">
          <span className={`w-2 h-2 rounded-full shrink-0 ${DOT_MAP[finding.type]}`} />
          {finding.title}
        </span>
        <span className="font-mono text-[0.72rem] text-textMuted shrink-0">
          Line {finding.line} · {Math.round(finding.confidence * 100)}%
        </span>
      </div>
      <p className="text-[0.85rem] text-textPrimary leading-snug mb-1.5">{finding.desc}</p>
      <p className="font-mono text-[0.73rem] text-textMuted leading-snug">
        Fix: {finding.fix}
      </p>
    </motion.button>
  );
}
