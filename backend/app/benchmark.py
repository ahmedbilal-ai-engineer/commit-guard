from __future__ import annotations

from .agent import run_audit_pipeline
from .models import BenchmarkCaseResult, BenchmarkRun
from .tenant_loader import load_tenant_benchmarks


def run_tenant_benchmark(tenant_id: str) -> BenchmarkRun:
    suite = load_tenant_benchmarks(tenant_id)
    cases = suite.get("cases", [])

    results: list[BenchmarkCaseResult] = []
    tp = 0
    fp = 0
    total_known_bugs = 0
    total_latency = 0

    for case in cases:
        is_real_bug = bool(case.get("is_real_bug", True))
        target_line = int(case.get("target_line", 1))
        if is_real_bug:
            total_known_bugs += 1

        audit = run_audit_pipeline(
            tenant_id=tenant_id,
            diff=case["diff"],
            filename=case["file"],
            record=False,
        )
        total_latency += audit.latency_ms

        if audit.status == "error":
            results.append(
                BenchmarkCaseResult(
                    commit=case["commit"],
                    file=case["file"],
                    known_defect=case["known_defect"],
                    target_line=None,
                    is_real_bug=is_real_bug,
                    outcome="Audit Error",
                    ok=False,
                    error_message=audit.error_message,
                    latency_ms=audit.latency_ms,
                )
            )
            continue

        matched = next(
            (f for f in audit.findings if abs(f.line - target_line) <= 3),
            audit.findings[0] if audit.findings else None,
        )

        if is_real_bug:
            if matched is not None:
                tp += 1
                outcome = "Caught"
                ok = True
            else:
                outcome = "Missed"
                ok = False
        else:
            if matched is not None:
                fp += 1
                outcome = "False Alarm"
                ok = False
            else:
                outcome = "Clean Pass"
                ok = True

        results.append(
            BenchmarkCaseResult(
                commit=case["commit"],
                file=case["file"],
                known_defect=case["known_defect"],
                target_line=matched.line if matched else (target_line if is_real_bug else None),
                is_real_bug=is_real_bug,
                outcome=outcome,
                ok=ok,
                matched_finding=matched.title if matched else None,
                finding_count=len(audit.findings),
                latency_ms=audit.latency_ms,
            )
        )

    precision = round((tp / (tp + fp)) * 100, 1) if (tp + fp) > 0 else None
    recall = round((tp / total_known_bugs) * 100, 1) if total_known_bugs > 0 else None
    avg_latency = round(total_latency / len(cases)) if cases else 0

    return BenchmarkRun(
        mode="ground-truth",
        tenant_id=tenant_id,
        suite_name=suite.get("suite_name", f"{tenant_id} Benchmark Suite"),
        total_cases=len(cases),
        total_known_bugs=total_known_bugs,
        actual_bugs_caught=tp,
        issues_flagged=tp + fp,
        false_alarms_raised=fp,
        precision=precision,
        recall=recall,
        avg_latency_ms=avg_latency,
        results=results,
    )
