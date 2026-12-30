"use client";

import { motion } from "framer-motion";

export type StepStatus = "idle" | "running" | "done";

const STEPS = [
  { id: "understand_diff", num: "1", label: "Understand Diff" },
  { id: "security_audit", num: "2", label: "Security Audit" },
  { id: "error_and_test_check", num: "3", label: "Error & Test Check" },
  { id: "synthesize_and_filter", num: "4", label: "Final Synthesis" },
];

interface PipelineStepsProps {
  statuses: StepStatus[];
}

export function PipelineSteps({ statuses }: PipelineStepsProps) {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 mb-5">
      {STEPS.map((step, idx) => {
        const status = statuses[idx] || "idle";
        const borderClass =
          status === "done"
            ? "border-pass text-textPrimary"
            : status === "running"
            ? "border-accent text-textPrimary"
            : "border-borderSubtle text-textMuted";

        const badgeClass =
          status === "done"
            ? "bg-pass border-pass text-accentInk"
            : status === "running"
            ? "bg-accent border-accent text-accentInk"
            : "border-borderSubtle text-textMuted";

        return (
          <motion.div
            key={step.id}
            animate={status === "running" ? { y: -1 } : { y: 0 }}
            transition={{ duration: 0.2 }}
            className={`bg-surface border px-3.5 py-3 flex items-center gap-2.5 text-sm transition-colors duration-200 ${borderClass}`}
          >
            <span
              className={`font-mono text-xs w-[22px] h-[22px] inline-flex items-center justify-center border shrink-0 transition-colors duration-200 ${badgeClass}`}
            >
              {status === "done" ? "✓" : step.num}
            </span>
            <span className="font-medium truncate">{step.label}</span>
          </motion.div>
        );
      })}
    </div>
  );
}
