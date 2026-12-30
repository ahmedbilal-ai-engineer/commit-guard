"use client";

import { useEffect, useMemo, useState } from "react";
import { motion } from "framer-motion";
import {
  auditLatestRepoCommitApi,
  fetchTenantReposApi,
  getActiveTenantBenchmarks,
  getActiveTenantBrand,
  getTenantStreamUrl,
  runAuditApi,
  runBenchmarkApi,
  runRepoBenchmarkApi,
  type AuditResult,
  type BenchmarkCaseResult,
  type ConnectedRepo,
  type Finding,
} from "@/config/tenant";
import { PipelineSteps, type StepStatus } from "@/components/PipelineSteps";
import { DiffViewer } from "@/components/DiffViewer";
import { FindingCard } from "@/components/FindingCard";
import { BenchmarkTable } from "@/components/BenchmarkTable";
import { HookModal } from "@/components/HookModal";
import { ConnectRepoModal } from "@/components/ConnectRepoModal";

type ViewId = "hero" | "studio" | "benchmark";

export default function CommitGuardWorkspace() {
  const brand = useMemo(() => getActiveTenantBrand(), []);
  const initialBench = useMemo(() => getActiveTenantBenchmarks(), []);

  const [view, setView] = useState<ViewId>("hero");
  const [hookOpen, setHookOpen] = useState(false);
  const [repoModalOpen, setRepoModalOpen] = useState(false);

  // Connected Repositories (strictly scoped to active tenant)
  const [repos, setRepos] = useState<ConnectedRepo[]>([]);
  const [activeRepo, setActiveRepo] = useState<ConnectedRepo | null>(null);
  const [sseConnected, setSseConnected] = useState(false);
  const [liveEventBanner, setLiveEventBanner] = useState<string | null>(null);

  // Live Review Studio state
  const [selectedSampleIdx, setSelectedSampleIdx] = useState(0);
  const [customMode, setCustomMode] = useState(false);
  const [customFilename, setCustomFilename] = useState("custom_patch.py");
  const [customDiff, setCustomDiff] = useState(brand.samples[0]?.diff || "");
  const [stepStatuses, setStepStatuses] = useState<StepStatus[]>(["idle", "idle", "idle", "idle"]);
  const [scanning, setScanning] = useState(false);
  const [scanKey, setScanKey] = useState(0);
  const [findings, setFindings] = useState<Finding[]>([]);
  const [hasAudited, setHasAudited] = useState(false);
  const [highlightedLine, setHighlightedLine] = useState<number | null>(null);
  const [auditSource, setAuditSource] = useState<"api" | "fallback" | "live-bridge" | null>(null);
  const [auditError, setAuditError] = useState<string | null>(null);
  const [intentSummary, setIntentSummary] = useState<string | null>(null);

  // Benchmark Lab state
  const [benchRows, setBenchRows] = useState<BenchmarkCaseResult[]>(
    initialBench.cases.map((c) => ({
      commit: c.commit,
      file: c.file,
      known_defect: c.known_defect,
      target_line: c.is_real_bug ? c.target_line : null,
      is_real_bug: c.is_real_bug,
      outcome: "Caught",
      ok: true,
      matched_finding: null,
      latency_ms: 0,
    }))
  );
  const [benchHasRun, setBenchHasRun] = useState(false);
  const [benchRunKey, setBenchRunKey] = useState(0);
  const [benchMetrics, setBenchMetrics] = useState<{
    caught: number;
    falseAlarms: number;
    commitsScanned: number;
    precision: number | null;
    recall: number | null;
  }>({
    caught: 0,
    falseAlarms: 0,
    commitsScanned: 0,
    precision: null,
    recall: null,
  });
  const [heroKpis, setHeroKpis] = useState<{
    recall: string;
    falseAlarms: string;
    latency: string;
    live: boolean;
  }>({
    recall: "—",
    falseAlarms: "—",
    latency: "—",
    live: false,
  });
  const [benchRunning, setBenchRunning] = useState(false);
  const [benchMode, setBenchMode] = useState<"tenant" | "repo">("tenant");
  const [benchError, setBenchError] = useState<string | null>(null);

  // Load connected repositories + live baseline benchmark KPIs for active tenant
  useEffect(() => {
    void fetchTenantReposApi().then((list) => {
      setRepos(list);
      if (list.length > 0) setActiveRepo(list[0]);
    });
    void runBenchmarkApi().then(({ data }) => {
      setHeroKpis({
        recall: data.recall !== null ? `${Math.round(data.recall)}%` : "N/A",
        falseAlarms: String(data.false_alarms_raised),
        latency:
          data.avg_latency_ms >= 1000
            ? `${(data.avg_latency_ms / 1000).toFixed(1)}s`
            : `${data.avg_latency_ms}ms`,
        live: true,
      });
    });
  }, []);

  // Real-time SSE Live Bridge: GET /v1/stream/{tenant_id}
  useEffect(() => {
    if (typeof window === "undefined" || typeof EventSource === "undefined") return;
    const streamUrl = getTenantStreamUrl();
    const es = new EventSource(streamUrl);

    es.addEventListener("connected", () => {
      setSseConnected(true);
    });

    es.addEventListener("audit_started", (evt) => {
      try {
        const data = JSON.parse((evt as MessageEvent).data) as {
          filename: string;
          diff: string;
          source: string;
          repo_url?: string | null;
        };
        setView("studio");
        setCustomMode(true);
        setCustomFilename(data.filename || "staged.diff");
        setCustomDiff(data.diff || "");
        setScanning(true);
        setScanKey((k) => k + 1);
        setFindings([]);
        setHasAudited(false);
        setHighlightedLine(null);
        setStepStatuses(["running", "idle", "idle", "idle"]);
        setLiveEventBanner(
          `Incoming ${data.source} audit on ${data.filename}`
        );
      } catch {
        // ignore malformed payload
      }
    });

    es.addEventListener("audit_step", (evt) => {
      try {
        const data = JSON.parse((evt as MessageEvent).data) as { index: number };
        setStepStatuses((prev) =>
          prev.map((_, i) =>
            i <= data.index ? "done" : i === data.index + 1 ? "running" : "idle"
          )
        );
      } catch {
        // ignore
      }
    });

    es.addEventListener("audit_complete", (evt) => {
      try {
        const data = JSON.parse((evt as MessageEvent).data) as AuditResult & { diff?: string };
        setView("studio");
        if (data.diff) {
          setCustomMode(true);
          setCustomFilename(data.filename);
          setCustomDiff(data.diff);
        }
        setStepStatuses(["done", "done", "done", "done"]);
        setScanning(false);
        setHasAudited(true);
        setAuditSource("live-bridge");
        setIntentSummary(data.intent_summary);
        setFindings(data.findings || []);
        if (data.findings && data.findings.length > 0) {
          setHighlightedLine(data.findings[0].line);
        }
        setLiveEventBanner(
          `Live ${data.source || "bridge"} review completed (${data.findings.length} findings · ${data.latency_ms}ms)`
        );
      } catch {
        // ignore
      }
    });

    es.onerror = () => {
      setSseConnected(false);
    };

    return () => {
      es.close();
      setSseConnected(false);
    };
  }, []);

  const activeSample = brand.samples[selectedSampleIdx] || brand.samples[0];
  const activeFilename = customMode ? customFilename : activeSample.file;
  const activeDiff = customMode ? customDiff : activeSample.diff;

  const handleSelectSample = (idx: number) => {
    setCustomMode(false);
    setSelectedSampleIdx(idx);
    setFindings([]);
    setHasAudited(false);
    setHighlightedLine(null);
    setIntentSummary(null);
    setLiveEventBanner(null);
    setStepStatuses(["idle", "idle", "idle", "idle"]);
  };

  const handleRunAudit = async () => {
    setScanning(true);
    setScanKey((k) => k + 1);
    setFindings([]);
    setHasAudited(false);
    setAuditError(null);
    setHighlightedLine(null);
    setLiveEventBanner(null);
    setStepStatuses(["running", "idle", "idle", "idle"]);

    const apiPromise = runAuditApi(activeDiff, activeFilename, activeRepo?.repo_url);

    const delay = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));
    await delay(380);
    setStepStatuses(["done", "running", "idle", "idle"]);
    await delay(380);
    setStepStatuses(["done", "done", "running", "idle"]);
    await delay(380);
    setStepStatuses(["done", "done", "done", "running"]);

    const { data, source } = await apiPromise;
    await delay(320);

    setStepStatuses(["done", "done", "done", "done"]);
    setScanning(false);
    setHasAudited(true);
    setAuditSource(source);
    setIntentSummary(data.intent_summary);
    if (data.status === "error") {
      setAuditError(data.error_message || "Audit pipeline returned an error.");
      setFindings([]);
    } else {
      setFindings(data.findings);
      if (data.findings.length > 0) {
        setHighlightedLine(data.findings[0].line);
      }
    }
  };

  const handleAuditLatestRepoCommit = async () => {
    if (!activeRepo) return;
    setScanning(true);
    setScanKey((k) => k + 1);
    setFindings([]);
    setHasAudited(false);
    setAuditError(null);
    setHighlightedLine(null);
    setLiveEventBanner(`Fetching latest commit from ${activeRepo.full_name} (${activeRepo.branch})...`);
    setStepStatuses(["running", "idle", "idle", "idle"]);

    try {
      const apiPromise = auditLatestRepoCommitApi(activeRepo);
      const delay = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));
      await delay(350);
      setStepStatuses(["done", "running", "idle", "idle"]);
      await delay(350);
      setStepStatuses(["done", "done", "running", "idle"]);
      await delay(350);
      setStepStatuses(["done", "done", "done", "running"]);

      const { data, source } = await apiPromise;
      await delay(260);

      setCustomMode(true);
      setCustomFilename(data.audit.filename);
      setCustomDiff(data.diff);
      setStepStatuses(["done", "done", "done", "done"]);
      setScanning(false);
      setHasAudited(true);
      setAuditSource(source);
      setIntentSummary(data.audit.intent_summary);
      if (data.audit.status === "error") {
        setAuditError(data.audit.error_message || "Audit pipeline returned an error.");
        setFindings([]);
      } else {
        setFindings(data.audit.findings);
        if (data.audit.findings.length > 0) {
          setHighlightedLine(data.audit.findings[0].line);
        }
      }
      setLiveEventBanner(
        `Audited ${data.repo_full_name} @ ${data.commit_sha} ("${data.commit_message}") · ${data.files_changed} file(s) changed`
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not fetch latest commit.";
      setScanning(false);
      setHasAudited(true);
      setAuditError(msg);
      setStepStatuses(["idle", "idle", "idle", "idle"]);
      setLiveEventBanner(`Audit Error: ${msg}`);
    }
  };

  const handleRunBenchmark = async (overrideMode?: "tenant" | "repo") => {
    const mode = overrideMode || (activeRepo && benchMode === "repo" ? "repo" : "tenant");
    setBenchRunning(true);
    setBenchError(null);
    try {
      const { data } =
        mode === "repo" && activeRepo
          ? await runRepoBenchmarkApi(activeRepo)
          : await runBenchmarkApi();
      setBenchRows(data.results);
      setBenchMetrics({
        caught: mode === "repo" ? (data.issues_flagged ?? data.actual_bugs_caught) : data.actual_bugs_caught,
        falseAlarms: data.false_alarms_raised,
        commitsScanned: data.total_cases,
        precision: data.precision,
        recall: data.recall,
      });
      if (mode === "tenant") {
        setHeroKpis({
          recall: data.recall !== null ? `${Math.round(data.recall)}%` : "N/A",
          falseAlarms: String(data.false_alarms_raised),
          latency:
            data.avg_latency_ms >= 1000
              ? `${(data.avg_latency_ms / 1000).toFixed(1)}s`
              : `${data.avg_latency_ms}ms`,
          live: true,
        });
      }
      setBenchHasRun(true);
      setBenchRunKey((k) => k + 1);
    } catch (err) {
      setBenchError(err instanceof Error ? err.message : "Evaluation failed.");
    } finally {
      setBenchRunning(false);
    }
  };

  return (
    <div className="min-h-screen bg-canvas text-textPrimary">
      {/* Top Bar */}
      <header className="sticky top-0 z-40 flex flex-wrap items-center justify-between gap-3 px-4 md:px-10 py-3.5 bg-canvas border-b border-borderSubtle">
        <button
          type="button"
          onClick={() => setView("hero")}
          className="flex items-center gap-3 text-left bg-transparent border-none p-0 cursor-pointer text-textPrimary"
        >
          <img
            src={brand.logo_path}
            alt={`${brand.name} emblem`}
            className="w-8 h-8 block"
          />
          <span className="font-display font-bold text-[1.1rem] tracking-tight">
            {brand.name}
          </span>
          <span className="font-mono text-[0.7rem] px-2 py-0.5 border border-borderSubtle text-textMuted uppercase tracking-wider">
            {brand.badge}
          </span>
        </button>

        <nav aria-label="Workspace navigation" className="flex items-center gap-1.5 flex-wrap">
          {(
            [
              ["hero", "Overview"],
              ["studio", "Live Review Studio"],
              ["benchmark", "Benchmark Lab"],
            ] as [ViewId, string][]
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => setView(id)}
              className={`font-body text-[0.85rem] font-medium px-3.5 py-1.5 border transition-colors cursor-pointer ${
                view === id
                  ? "text-textPrimary bg-surface border-borderSubtle"
                  : "text-textMuted bg-transparent border-transparent hover:text-textPrimary"
              }`}
            >
              {label}
            </button>
          ))}
        </nav>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setRepoModalOpen(true)}
            className="font-mono text-xs uppercase tracking-wider px-3.5 py-2 bg-surface text-textPrimary border border-borderSubtle cursor-pointer hover:border-accent transition-colors"
          >
            {activeRepo ? `Repo: ${activeRepo.full_name.split("/")[1]}` : "Connect Repo"}
          </button>
          <button
            type="button"
            onClick={() => setHookOpen(true)}
            className="chamfer-sm font-mono text-xs uppercase tracking-wider px-4 py-2 bg-accent text-accentInk border-none cursor-pointer hover:opacity-90 transition-opacity"
          >
            Pre-Push Hook
          </button>
        </div>
      </header>

      {/* SCREEN 1: OVERVIEW (HERO) */}
      {view === "hero" && (
        <main className="min-h-[calc(100svh-64px)] max-w-[1360px] mx-auto px-5 md:px-16 py-10 md:py-16 grid grid-cols-1 lg:grid-cols-[1.15fr_0.85fr] items-center gap-8">
          <div>
            <motion.div
              initial={{ opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.6, delay: 0.05, ease: [0.16, 1, 0.3, 1] }}
              className="font-mono text-xs tracking-[0.12em] uppercase text-accent mb-4"
            >
              {brand.eyebrow}
            </motion.div>

            <h1 className="font-display font-bold text-[clamp(2.6rem,6vw,5.2rem)] leading-[0.96] tracking-[-0.03em] m-0 mb-6">
              {brand.headline.map((line, idx) => (
                <motion.span
                  key={line}
                  initial={{ opacity: 0, y: 22, clipPath: "inset(0 0 100% 0)" }}
                  animate={{ opacity: 1, y: 0, clipPath: "inset(0 0 0% 0)" }}
                  transition={{
                    duration: 0.78,
                    delay: 0.12 + idx * 0.1,
                    ease: [0.16, 1, 0.3, 1],
                  }}
                  className={`block ${
                    idx === 1
                      ? "pl-[min(64px,6vw)]"
                      : idx === 2
                      ? "pl-[min(128px,12vw)] text-accent"
                      : ""
                  }`}
                >
                  {line}
                </motion.span>
              ))}
            </h1>

            <motion.p
              initial={{ opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.7, delay: 0.42, ease: [0.16, 1, 0.3, 1] }}
              className="max-w-[500px] text-textMuted text-base leading-relaxed mb-8"
            >
              {brand.subheadline}
            </motion.p>

            <motion.div
              initial={{ opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.7, delay: 0.52, ease: [0.16, 1, 0.3, 1] }}
              className="flex flex-wrap gap-3.5"
            >
              <button
                type="button"
                onClick={() => {
                  setView("studio");
                  void handleRunAudit();
                }}
                className="chamfer-md font-mono text-xs font-semibold uppercase tracking-wider px-7 py-3.5 bg-accent text-accentInk border border-accent cursor-pointer hover:opacity-90 transition-opacity"
              >
                Run Live Audit
              </button>
              <button
                type="button"
                onClick={() => setView("benchmark")}
                className="font-mono text-xs font-medium uppercase tracking-wider px-6 py-3.5 bg-surface text-textPrimary border border-borderSubtle cursor-pointer hover:border-accent transition-colors"
              >
                Open Benchmark Lab
              </button>
            </motion.div>
          </div>

          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.85, delay: 0.25, ease: [0.16, 1, 0.3, 1] }}
            className="bg-surface border border-borderSubtle p-7 md:p-12 flex flex-col items-center justify-center gap-6"
          >
            <img
              src={brand.logo_path}
              alt={`${brand.name} geometric emblem`}
              className="w-[min(220px,58%)] h-auto"
            />
            <div className="w-full grid grid-cols-3 border-t border-borderSubtle pt-4 gap-3 text-center">
              <div>
                <div className="font-mono text-lg font-bold text-textPrimary">
                  {heroKpis.recall}
                </div>
                <div className="text-[0.72rem] text-textMuted uppercase tracking-wider mt-0.5">
                  Recall Rate
                </div>
              </div>
              <div>
                <div className="font-mono text-lg font-bold text-textPrimary">
                  {heroKpis.falseAlarms}
                </div>
                <div className="text-[0.72rem] text-textMuted uppercase tracking-wider mt-0.5">
                  False Alarms
                </div>
              </div>
              <div>
                <div className="font-mono text-lg font-bold text-textPrimary">
                  {heroKpis.latency}
                </div>
                <div className="text-[0.72rem] text-textMuted uppercase tracking-wider mt-0.5">
                  Avg Latency
                </div>
              </div>
            </div>
          </motion.div>
        </main>
      )}

      {/* SCREEN 2: LIVE REVIEW STUDIO */}
      {view === "studio" && (
        <section className="max-w-[1360px] mx-auto px-4 md:px-10 pt-7 pb-16">
          <div className="flex flex-wrap items-end justify-between gap-4 mb-5">
            <div>
              <div className="flex flex-wrap items-center gap-2.5 mb-1">
                <h2 className="font-display text-2xl md:text-[1.75rem] font-bold tracking-tight m-0">
                  Live Review Studio
                </h2>
                {activeRepo && (
                  <>
                    <button
                      type="button"
                      onClick={() => setRepoModalOpen(true)}
                      className="font-mono text-[0.72rem] px-2.5 py-1 bg-surface border border-accent text-textPrimary cursor-pointer"
                    >
                      {activeRepo.full_name} · {activeRepo.branch}
                    </button>
                    <button
                      type="button"
                      disabled={scanning}
                      onClick={() => void handleAuditLatestRepoCommit()}
                      className="font-mono text-[0.72rem] uppercase tracking-wider px-2.5 py-1 bg-accent text-accentInk border border-accent cursor-pointer disabled:opacity-60"
                    >
                      {scanning ? "Fetching..." : "Audit Latest Commit"}
                    </button>
                  </>
                )}
                <span className="inline-flex items-center gap-1.5 font-mono text-[0.7rem] px-2 py-0.5 border border-borderSubtle text-textMuted uppercase">
                  <span
                    className={`w-1.5 h-1.5 rounded-full ${
                      sseConnected ? "bg-pass" : "bg-textMuted"
                    }`}
                  />
                  {sseConnected ? "SSE Bridge Live" : "SSE Standby"}
                </span>
              </div>
              <p className="text-textMuted text-sm m-0">{brand.studio_subtitle}</p>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <select
                aria-label="Select sample diff"
                value={customMode ? "custom" : String(selectedSampleIdx)}
                onChange={(e) => {
                  if (e.target.value === "custom") {
                    setCustomMode(true);
                  } else {
                    handleSelectSample(Number(e.target.value));
                  }
                }}
                className="font-mono text-xs px-3 py-2.5 bg-surface text-textPrimary border border-borderSubtle"
              >
                {brand.samples.map((s, i) => (
                  <option key={s.id} value={i}>
                    {s.label}
                  </option>
                ))}
                <option value="custom">Paste Custom git diff...</option>
              </select>

              <button
                type="button"
                disabled={scanning}
                onClick={() => void handleRunAudit()}
                className="chamfer-md font-mono text-xs font-semibold uppercase tracking-wider px-6 py-2.5 bg-accent text-accentInk border border-accent cursor-pointer disabled:opacity-60"
              >
                {scanning ? "Auditing..." : "Run 4-Step Audit"}
              </button>
            </div>
          </div>

          {liveEventBanner && (
            <div className="mb-4 px-3.5 py-2 bg-surface border border-accent font-mono text-xs text-textPrimary flex items-center justify-between gap-2">
              <span>{liveEventBanner}</span>
              <button
                type="button"
                onClick={() => setLiveEventBanner(null)}
                className="bg-transparent border-none text-textMuted cursor-pointer font-mono text-xs"
              >
                Dismiss
              </button>
            </div>
          )}

          {customMode && (
            <div className="bg-surface border border-borderSubtle p-4 mb-5">
              <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                <label className="font-mono text-xs text-textMuted uppercase tracking-wider">
                  Unified Git Diff
                </label>
                <input
                  type="text"
                  value={customFilename}
                  onChange={(e) => setCustomFilename(e.target.value)}
                  placeholder="path/to/file.py"
                  className="font-mono text-xs px-2.5 py-1 bg-canvas border border-borderSubtle text-textPrimary"
                />
              </div>
              <textarea
                rows={6}
                value={customDiff}
                onChange={(e) => setCustomDiff(e.target.value)}
                className="w-full font-mono text-xs p-3 bg-canvas border border-borderSubtle text-textPrimary focus:outline-none focus:border-accent"
                placeholder="@@ -10,4 +10,5 @@ ..."
              />
            </div>
          )}

          <PipelineSteps statuses={stepStatuses} />

          <div className="grid grid-cols-1 lg:grid-cols-[1.25fr_0.75fr] gap-4 items-start">
            <DiffViewer
              filename={activeFilename}
              diff={activeDiff}
              scanning={scanning}
              scanKey={scanKey}
              highlightedLine={highlightedLine}
            />

            <div className="bg-surface border border-borderSubtle overflow-hidden">
              <div className="flex items-center justify-between px-4 py-2.5 border-b border-borderSubtle bg-subtle font-mono text-xs text-textMuted">
                <span>Structured Review</span>
                <span>
                  {scanning
                    ? "Scanning..."
                    : `${findings.length} finding${findings.length === 1 ? "" : "s"}`}
                  {auditSource === "live-bridge"
                    ? " · Live Bridge"
                    : auditSource === "api"
                    ? " · API"
                    : auditSource === "fallback"
                    ? " · Demo"
                    : ""}
                </span>
              </div>

              <div className="p-3.5 flex flex-col gap-2.5 min-h-[280px]">
                {intentSummary && (
                  <p className="font-mono text-[0.72rem] text-textMuted m-0 pb-2 border-b border-borderSubtle">
                    {intentSummary}
                  </p>
                )}

                {!hasAudited && !scanning && (
                  <p className="text-textMuted text-sm m-0">
                    Click <strong className="text-textPrimary">Run 4-Step Audit</strong> or trigger a local{" "}
                    <code className="font-mono text-textPrimary">git commit</code> with the Pre-Commit Live Bridge installed.
                  </p>
                )}

                {auditError && (
                  <p className="text-danger font-mono text-xs m-0 p-2.5 border border-danger bg-canvas">
                    AUDIT ERROR: {auditError}
                  </p>
                )}

                {hasAudited && !auditError && findings.length === 0 && (
                  <p className="text-pass font-mono text-xs m-0">
                    ✓ Zero high-signal defects detected. Safe to push.
                  </p>
                )}

                {findings.map((finding, idx) => (
                  <FindingCard
                    key={`${finding.title}-${finding.line}-${idx}`}
                    finding={finding}
                    index={idx}
                    active={highlightedLine === finding.line}
                    onSelect={(ln) => setHighlightedLine(ln)}
                  />
                ))}
              </div>
            </div>
          </div>
        </section>
      )}

      {/* SCREEN 3: BENCHMARK LAB */}
      {view === "benchmark" && (
        <section className="max-w-[1360px] mx-auto px-4 md:px-10 pt-7 pb-16">
          <div className="flex flex-wrap items-end justify-between gap-4 mb-5">
            <div>
              <h2 className="font-display text-2xl md:text-[1.75rem] font-bold tracking-tight m-0 mb-1">
                Real-World Bug Benchmark Lab
              </h2>
              <p className="text-textMuted text-sm m-0">
                {benchMode === "repo" && activeRepo
                  ? `Live commit history audit for ${activeRepo.full_name} (${activeRepo.branch}) — last 5 real commits.`
                  : brand.benchmark_subtitle}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2.5">
              {activeRepo && (
                <div className="flex border border-borderSubtle bg-surface">
                  <button
                    type="button"
                    onClick={() => {
                      setBenchMode("repo");
                      void handleRunBenchmark("repo");
                    }}
                    className={`font-mono text-xs px-3 py-2.5 border-none cursor-pointer ${
                      benchMode === "repo"
                        ? "bg-subtle text-textPrimary font-semibold"
                        : "bg-transparent text-textMuted"
                    }`}
                  >
                    Repo: {activeRepo.full_name.split("/")[1]}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setBenchMode("tenant");
                      void handleRunBenchmark("tenant");
                    }}
                    className={`font-mono text-xs px-3 py-2.5 border-none border-l border-borderSubtle cursor-pointer ${
                      benchMode === "tenant"
                        ? "bg-subtle text-textPrimary font-semibold"
                        : "bg-transparent text-textMuted"
                    }`}
                  >
                    Ground-Truth Suite
                  </button>
                </div>
              )}
              <button
                type="button"
                disabled={benchRunning}
                onClick={() => void handleRunBenchmark()}
                className="chamfer-md font-mono text-xs font-semibold uppercase tracking-wider px-6 py-3 bg-accent text-accentInk border border-accent cursor-pointer disabled:opacity-60"
              >
                {benchRunning
                  ? "Evaluating..."
                  : benchMode === "repo" && activeRepo
                  ? "Audit Last 5 Commits"
                  : "Run Evaluation Suite"}
              </button>
            </div>
          </div>

          {benchError && (
            <div className="mb-4 px-3.5 py-2 bg-surface border border-danger font-mono text-xs text-danger">
              {benchError}
            </div>
          )}

          <BenchmarkTable
            mode={benchMode === "repo" && activeRepo ? "live-repo" : "ground-truth"}
            caught={benchMetrics.caught}
            falseAlarms={benchMetrics.falseAlarms}
            commitsScanned={benchMetrics.commitsScanned}
            precision={benchMetrics.precision}
            recall={benchMetrics.recall}
            hasRun={benchHasRun}
            runKey={benchRunKey}
            rows={benchRows}
          />
        </section>
      )}

      {/* MODALS */}
      <HookModal open={hookOpen} brand={brand} onClose={() => setHookOpen(false)} />
      <ConnectRepoModal
        open={repoModalOpen}
        brand={brand}
        repos={repos}
        activeRepo={activeRepo}
        onSelectRepo={(repo) => {
          setActiveRepo(repo);
          setBenchMode("repo");
        }}
        onRepoConnected={(repo) => {
          setRepos((prev) => [repo, ...prev.filter((r) => r.full_name !== repo.full_name)]);
          setActiveRepo(repo);
          setBenchMode("repo");
        }}
        onClose={() => setRepoModalOpen(false)}
      />
    </div>
  );
}
