"use client";

import { useEffect, useState } from "react";
import type { BenchmarkCaseResult } from "@/config/tenant";

function useRollupNumber(target: number | null, triggerKey: number): number | null {
  const [val, setVal] = useState<number | null>(target === null ? null : 0);

  useEffect(() => {
    if (target === null) {
      setVal(null);
      return;
    }
    if (triggerKey === 0) {
      setVal(0);
      return;
    }
    let current = 0;
    const steps = 22;
    const increment = target / steps;
    const timer = setInterval(() => {
      current += increment;
      if (current >= target) {
        setVal(target);
        clearInterval(timer);
      } else {
        setVal(Math.round(current * 10) / 10);
      }
    }, 26);
    return () => clearInterval(timer);
  }, [target, triggerKey]);

  return val;
}

interface BenchmarkTableProps {
  mode: "ground-truth" | "live-repo";
  caught: number;
  falseAlarms: number;
  commitsScanned: number;
  precision: number | null;
  recall: number | null;
  hasRun: boolean;
  runKey: number;
  rows: BenchmarkCaseResult[];
}

export function BenchmarkTable({
  mode,
  caught,
  falseAlarms,
  commitsScanned,
  precision,
  recall,
  hasRun,
  runKey,
  rows,
}: BenchmarkTableProps) {
  const animCaught = useRollupNumber(caught, runKey);
  const animSecond = useRollupNumber(mode === "live-repo" ? commitsScanned : falseAlarms, runKey);
  const animPrecision = useRollupNumber(precision, runKey);
  const animRecall = useRollupNumber(recall, runKey);

  const isLiveRepo = mode === "live-repo";

  const pillClass = (r: BenchmarkCaseResult) => {
    if (r.outcome === "Flagged") return "text-warn border-warn";
    if (r.outcome === "Audit Error" || r.outcome === "False Alarm" || r.outcome === "Missed") {
      return "text-danger border-danger";
    }
    if (r.outcome === "Skipped") return "text-textMuted border-borderSubtle";
    return "text-pass border-pass";
  };

  return (
    <div>
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5 my-5">
        <div
          className={`bg-surface border border-borderSubtle border-t-[3px] p-5 ${
            isLiveRepo && caught > 0 ? "border-t-warn" : "border-t-pass"
          }`}
        >
          <div className="font-mono text-4xl font-bold leading-none mb-1.5 text-textPrimary">
            {animCaught !== null ? Math.round(animCaught) : "—"}
          </div>
          <div className="text-sm font-semibold mb-1 text-textPrimary">
            {isLiveRepo ? "Issues Flagged" : "Actual Bugs Caught"}
          </div>
          <div className="text-xs text-textMuted">
            {isLiveRepo
              ? "Total security, error, and validation issues detected."
              : "Verified defects matched at exact line range."}
          </div>
        </div>

        <div
          className={`bg-surface border border-borderSubtle border-t-[3px] p-5 ${
            isLiveRepo ? "border-t-accent" : "border-t-danger"
          }`}
        >
          <div className="font-mono text-4xl font-bold leading-none mb-1.5 text-textPrimary">
            {animSecond !== null ? Math.round(animSecond) : "—"}
          </div>
          <div className="text-sm font-semibold mb-1 text-textPrimary">
            {isLiveRepo ? "Commits Scanned" : "False Alarms Raised"}
          </div>
          <div className="text-xs text-textMuted">
            {isLiveRepo
              ? "Recent repository commits audited across all code files."
              : "Flagged warnings that were not real defects."}
          </div>
        </div>

        <div className="bg-surface border border-borderSubtle border-t-[3px] border-t-accent p-5">
          <div className="font-mono text-4xl font-bold leading-none mb-1.5 text-textPrimary">
            {hasRun
              ? animPrecision !== null
                ? `${Math.round(animPrecision)}%`
                : "N/A"
              : "—"}
          </div>
          <div className="text-sm font-semibold mb-1 text-textPrimary">Precision Score</div>
          <div className="text-xs text-textMuted">
            {isLiveRepo
              ? "Requires ground-truth labels (available in Ground-Truth Suite)."
              : "Signal-to-noise ratio of agent alerts."}
          </div>
        </div>

        <div className="bg-surface border border-borderSubtle border-t-[3px] border-t-accent p-5">
          <div className="font-mono text-4xl font-bold leading-none mb-1.5 text-textPrimary">
            {hasRun
              ? animRecall !== null
                ? `${Math.round(animRecall)}%`
                : "N/A"
              : "—"}
          </div>
          <div className="text-sm font-semibold mb-1 text-textPrimary">Recall Score</div>
          <div className="text-xs text-textMuted">
            {isLiveRepo
              ? "Requires ground-truth labels (available in Ground-Truth Suite)."
              : "Percentage of known bugs intercepted."}
          </div>
        </div>
      </div>

      <div className="overflow-x-auto bg-surface border border-borderSubtle">
        <table className="w-full border-collapse text-sm">
          <thead>
            <tr className="bg-subtle border-b border-borderSubtle">
              <th className="text-left px-3.5 py-3 font-mono text-[0.72rem] uppercase tracking-wider text-textMuted">
                Commit ID
              </th>
              <th className="text-left px-3.5 py-3 font-mono text-[0.72rem] uppercase tracking-wider text-textMuted">
                Module / File
              </th>
              <th className="text-left px-3.5 py-3 font-mono text-[0.72rem] uppercase tracking-wider text-textMuted">
                {isLiveRepo ? "Commit Message" : "Known Defect"}
              </th>
              <th className="text-left px-3.5 py-3 font-mono text-[0.72rem] uppercase tracking-wider text-textMuted">
                Target Line
              </th>
              <th className="text-left px-3.5 py-3 font-mono text-[0.72rem] uppercase tracking-wider text-textMuted">
                Outcome
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.commit} className="border-b border-borderSubtle last:border-b-0">
                <td className="px-3.5 py-3 font-mono text-textPrimary">{r.commit}</td>
                <td className="px-3.5 py-3 font-mono text-textPrimary">{r.file}</td>
                <td className="px-3.5 py-3 text-textPrimary">
                  <div>{r.known_defect}</div>
                  {hasRun && r.matched_finding && isLiveRepo && (
                    <div className="font-mono text-[0.72rem] text-warn mt-0.5">
                      {r.matched_finding}
                    </div>
                  )}
                  {hasRun && r.error_message && (
                    <div className="font-mono text-[0.72rem] text-danger mt-0.5">
                      {r.error_message}
                    </div>
                  )}
                </td>
                <td className="px-3.5 py-3 font-mono text-textPrimary">
                  {hasRun
                    ? r.target_line !== null && r.target_line !== undefined
                      ? `L${r.target_line}`
                      : "—"
                    : r.target_line !== null && r.target_line !== undefined && !isLiveRepo
                    ? `L${r.target_line}`
                    : "—"}
                </td>
                <td className="px-3.5 py-3">
                  {hasRun ? (
                    <span className={`font-mono text-[0.7rem] px-2 py-0.5 border uppercase ${pillClass(r)}`}>
                      {r.outcome}
                    </span>
                  ) : (
                    <span className="font-mono text-[0.7rem] px-2 py-0.5 border border-borderSubtle text-textMuted uppercase">
                      Pending
                    </span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
