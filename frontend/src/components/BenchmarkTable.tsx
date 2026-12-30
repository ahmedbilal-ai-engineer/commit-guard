"use client";

import { useEffect, useState } from "react";
import type { BenchmarkCaseResult } from "@/config/tenant";

function useRollupNumber(target: number, triggerKey: number): number {
  const [val, setVal] = useState(0);

  useEffect(() => {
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
  caught: number;
  falseAlarms: number;
  precision: number;
  recall: number;
  hasRun: boolean;
  runKey: number;
  rows: BenchmarkCaseResult[];
}

export function BenchmarkTable({
  caught,
  falseAlarms,
  precision,
  recall,
  hasRun,
  runKey,
  rows,
}: BenchmarkTableProps) {
  const animCaught = useRollupNumber(caught, runKey);
  const animFalse = useRollupNumber(falseAlarms, runKey);
  const animPrecision = useRollupNumber(precision, runKey);
  const animRecall = useRollupNumber(recall, runKey);

  return (
    <div>
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5 my-5">
        <div className="bg-surface border border-borderSubtle border-t-[3px] border-t-pass p-5">
          <div className="font-mono text-4xl font-bold leading-none mb-1.5 text-textPrimary">
            {Math.round(animCaught)}
          </div>
          <div className="text-sm font-semibold mb-1 text-textPrimary">Actual Bugs Caught</div>
          <div className="text-xs text-textMuted">
            Verified defects matched at exact line range.
          </div>
        </div>

        <div className="bg-surface border border-borderSubtle border-t-[3px] border-t-danger p-5">
          <div className="font-mono text-4xl font-bold leading-none mb-1.5 text-textPrimary">
            {Math.round(animFalse)}
          </div>
          <div className="text-sm font-semibold mb-1 text-textPrimary">False Alarms Raised</div>
          <div className="text-xs text-textMuted">
            Flagged warnings that were not real defects.
          </div>
        </div>

        <div className="bg-surface border border-borderSubtle border-t-[3px] border-t-accent p-5">
          <div className="font-mono text-4xl font-bold leading-none mb-1.5 text-textPrimary">
            {Math.round(animPrecision)}%
          </div>
          <div className="text-sm font-semibold mb-1 text-textPrimary">Precision Score</div>
          <div className="text-xs text-textMuted">
            Signal-to-noise ratio of agent alerts.
          </div>
        </div>

        <div className="bg-surface border border-borderSubtle border-t-[3px] border-t-accent p-5">
          <div className="font-mono text-4xl font-bold leading-none mb-1.5 text-textPrimary">
            {Math.round(animRecall)}%
          </div>
          <div className="text-sm font-semibold mb-1 text-textPrimary">Recall Score</div>
          <div className="text-xs text-textMuted">
            Percentage of known bugs intercepted.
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
                Known Defect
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
                <td className="px-3.5 py-3 text-textPrimary">{r.known_defect}</td>
                <td className="px-3.5 py-3 font-mono text-textPrimary">L{r.target_line}</td>
                <td className="px-3.5 py-3">
                  {hasRun ? (
                    <span
                      className={`font-mono text-[0.7rem] px-2 py-0.5 border uppercase ${
                        r.ok
                          ? "text-pass border-pass"
                          : "text-danger border-danger"
                      }`}
                    >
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
