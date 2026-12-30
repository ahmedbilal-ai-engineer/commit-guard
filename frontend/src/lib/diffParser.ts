export interface ParsedDiffLine {
  num: number;
  kind: "add" | "del" | "ctx";
  sig: "+" | "-" | " ";
  code: string;
}

export function parseUnifiedDiff(diff: string): {
  lines: ParsedDiffLine[];
  additions: number;
  deletions: number;
} {
  const lines: ParsedDiffLine[] = [];
  let curLine = 1;
  let additions = 0;
  let deletions = 0;
  const hunkRe = /^@@\s+-\d+(?:,\d+)?\s+\+(\d+)(?:,\d+)?\s+@@/;

  for (const raw of diff.split(/\r?\n/)) {
    if (
      raw.startsWith("diff --git") ||
      raw.startsWith("index ") ||
      raw.startsWith("--- ") ||
      raw.startsWith("+++ ")
    ) {
      continue;
    }
    const match = raw.match(hunkRe);
    if (match) {
      curLine = parseInt(match[1], 10);
      continue;
    }
    if (raw.startsWith("+") && !raw.startsWith("+++")) {
      lines.push({ num: curLine, kind: "add", sig: "+", code: raw.slice(1) });
      curLine += 1;
      additions += 1;
    } else if (raw.startsWith("-") && !raw.startsWith("---")) {
      lines.push({ num: curLine, kind: "del", sig: "-", code: raw.slice(1) });
      deletions += 1;
    } else {
      const code = raw.startsWith(" ") ? raw.slice(1) : raw;
      if (raw.length === 0 && lines.length === 0) continue;
      lines.push({ num: curLine, kind: "ctx", sig: " ", code });
      curLine += 1;
    }
  }

  return { lines, additions, deletions };
}
