"use client";

import { useEffect, useRef } from "react";
import { parseUnifiedDiff } from "@/lib/diffParser";

interface DiffViewerProps {
  filename: string;
  diff: string;
  scanning: boolean;
  scanKey: number;
  highlightedLine: number | null;
}

export function DiffViewer({
  filename,
  diff,
  scanning,
  scanKey,
  highlightedLine,
}: DiffViewerProps) {
  const { lines, additions, deletions } = parseUnifiedDiff(diff);
  const lineRefs = useRef<Record<number, HTMLDivElement | null>>({});

  useEffect(() => {
    if (highlightedLine !== null) {
      const target = lineRefs.current[highlightedLine];
      if (target) {
        target.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    }
  }, [highlightedLine]);

  return (
    <div className="bg-surface border border-borderSubtle overflow-hidden">
      <div className="flex items-center justify-between px-4 py-2.5 border-b border-borderSubtle bg-subtle font-mono text-xs text-textMuted">
        <span className="truncate">{filename}</span>
        <span className="shrink-0 ml-3">
          +{additions} / -{deletions} lines
        </span>
      </div>

      <div className="relative overflow-x-auto min-h-[260px]">
        {scanning && (
          <div
            key={scanKey}
            className="scan-bar-active absolute left-0 right-0 h-[30px] bg-accent pointer-events-none z-10"
          />
        )}

        <div className="py-1">
          {lines.map((line, index) => {
            const isHighlighted = highlightedLine === line.num;
            const kindClass =
              line.kind === "add"
                ? "diff-line-add"
                : line.kind === "del"
                ? "diff-line-del"
                : "";
            const sigClass =
              line.kind === "add"
                ? "text-pass"
                : line.kind === "del"
                ? "text-danger"
                : "text-textMuted";

            return (
              <div
                key={`${line.num}-${line.kind}-${index}`}
                ref={(el) => {
                  if (line.kind !== "del" || !lineRefs.current[line.num]) {
                    lineRefs.current[line.num] = el;
                  }
                }}
                className={`grid grid-cols-[44px_20px_1fr] px-3 py-1 font-mono text-[0.8rem] leading-relaxed whitespace-pre transition-colors ${kindClass} ${
                  isHighlighted ? "diff-line-pulse" : ""
                }`}
              >
                <span className="text-textMuted select-none">{line.num}</span>
                <span className={`select-none font-bold ${sigClass}`}>{line.sig}</span>
                <span className="text-textPrimary">{line.code}</span>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
