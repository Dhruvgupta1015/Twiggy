"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { getTheme, setTheme, type ThemeMode } from "@/lib/session";
import {
  GenieMark,
  IconBarChart,
  IconCheck,
  IconChevronLeft,
  IconMoon,
  IconShieldAlert,
  IconSparkles,
  IconSun,
  IconX,
} from "@/components/Icons";

export interface EvalSummary {
  model: string;
  intents_run: number;
  task_success_rate: number;
  constraint_violations_total: number;
  intents_with_violations: number;
  avg_tool_calls: number;
  avg_latency_ms: number;
  input_tokens: number;
  output_tokens: number;
  estimated_cost_usd: number | null;
  estimated_cost_note: string | null;
  errors: number;
}

export interface EvalResultRow {
  intent_id: number;
  text: string;
  passed: boolean;
  violations: string[];
  task_checks: Record<string, boolean>;
  tool_calls: number;
  llm_calls: number;
  latency_ms: number;
  input_tokens: number;
  output_tokens: number;
  order_placed: boolean;
  final_message: string;
  error: string | null;
}

export interface EvalSnapshot {
  generated_at: string;
  summary: EvalSummary;
  results: EvalResultRow[];
}

type Filter = "all" | "failed" | "passed";

function getFailureReasons(row: EvalResultRow): string[] {
  const reasons: string[] = [];
  if (row.error) reasons.push(`error: ${row.error}`);
  if (Array.isArray(row.violations) && row.violations.length > 0) {
    reasons.push(`violations: ${row.violations.join(", ")}`);
  }
  const failedChecks = Object.entries(row.task_checks ?? {})
    .filter(([, ok]) => ok === false)
    .map(([name]) => `${name}: false`);
  if (failedChecks.length > 0) {
    reasons.push(`task_checks (${failedChecks.join(", ")})`);
  }
  return reasons;
}

function formatGeneratedAt(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return `${date.toISOString().slice(0, 16).replace("T", " ")} UTC`;
}

export function EvalsView({
  snapshot,
  evalGeneratedAt,
  evalSourceCommit,
}: {
  snapshot: EvalSnapshot;
  evalGeneratedAt: string;
  evalSourceCommit: string;
}) {
  const [theme, setThemeState] = useState<ThemeMode>("dark");
  const [filter, setFilter] = useState<Filter>("all");
  const [expandedId, setExpandedId] = useState<number | null>(null);

  useEffect(() => {
    setThemeState(getTheme());
  }, []);

  function toggleTheme() {
    const next: ThemeMode = theme === "dark" ? "light" : "dark";
    setThemeState(next);
    setTheme(next);
  }

  const { summary, results } = snapshot;

  const passedCount = useMemo(
    () => results.filter((row) => row.passed).length,
    [results],
  );
  const failedCount = results.length - passedCount;

  const visibleRows = useMemo(() => {
    if (filter === "failed") return results.filter((row) => !row.passed);
    if (filter === "passed") return results.filter((row) => row.passed);
    return results;
  }, [results, filter]);

  const cards = [
    {
      label: "passed / intents_run",
      value: `${passedCount} / ${summary.intents_run}`,
      tone: failedCount === 0 ? "ok" : "accent",
      sub: `${failedCount} failed`,
    },
    {
      label: "task_success_rate",
      value: `${summary.task_success_rate} (${(summary.task_success_rate * 100).toFixed(1)}%)`,
      tone: summary.task_success_rate >= 0.95 ? "ok" : "warn",
      sub: "Recorded task pass ratio",
    },
    {
      label: "constraint_violations_total",
      value: String(summary.constraint_violations_total),
      tone: summary.constraint_violations_total === 0 ? "ok" : "danger",
      sub: `intents_with_violations: ${summary.intents_with_violations}`,
    },
    {
      label: "errors",
      value: String(summary.errors),
      tone: summary.errors === 0 ? "ok" : "danger",
      sub: "Runtime or model errors",
    },
    {
      label: "avg_tool_calls",
      value: String(summary.avg_tool_calls),
      tone: "default",
      sub: "Average MCP calls per intent",
    },
    {
      label: "avg_latency_ms",
      value: `${summary.avg_latency_ms.toLocaleString("en-US")} ms`,
      tone: "default",
      sub: `${(summary.avg_latency_ms / 1000).toFixed(2)}s average`,
    },
    {
      label: "input_tokens",
      value: summary.input_tokens.toLocaleString("en-US"),
      tone: "default",
      sub: "Total prompt tokens",
    },
    {
      label: "output_tokens",
      value: summary.output_tokens.toLocaleString("en-US"),
      tone: "default",
      sub: "Total completion tokens",
    },
  ];

  return (
    <>
      <div className="ambient-bg" />
      <div className="page-shell app-shell">
        <header className="navbar">
          <div className="nav-left">
            <Link href="/" className="brand-lockup">
              <GenieMark size={32} />
              <div style={{ display: "flex", flexDirection: "column" }}>
                <span className="brand-name" style={{ fontSize: "1.1rem" }}>Twiggy Genie</span>
                <span style={{ fontSize: "0.66rem", color: "var(--muted)", fontWeight: 600 }}>
                  Evaluation Snapshot
                </span>
              </div>
            </Link>
          </div>

          <nav className="nav-tabs desktop-nav-tabs" aria-label="Primary navigation">
            <Link href="/chat" className="nav-tab">
              <IconSparkles size={15} />
              Genie AI
            </Link>
            <Link href="/evals" className="nav-tab active" aria-current="page">
              <IconBarChart size={15} />
              Evals
            </Link>
          </nav>

          <div className="nav-right">
            <Link href="/chat" className="btn btn-ghost btn-sm evals-back-btn">
              <IconChevronLeft size={14} />
              Workspace
            </Link>
            <button type="button" className="icon-btn" onClick={toggleTheme} aria-label="Toggle color theme">
              {theme === "dark" ? <IconSun size={15} /> : <IconMoon size={15} />}
            </button>
          </div>
        </header>

        <main className="evals-container">
          <section className="glass evals-hero anim-fade-up">
            <div className="evals-hero-top">
              <div>
                <div className="pill pill-accent" style={{ marginBottom: 10 }}>
                  <IconBarChart size={13} /> Static Eval Snapshot
                </div>
                <h1 className="font-display evals-title">Evaluation Dashboard</h1>
                <p className="evals-note">
                  Eval run generated {formatGeneratedAt(evalGeneratedAt)} (commit{" "}
                  <code className="font-mono evals-commit">{evalSourceCommit}</code>). This page is a static snapshot; live runs are not shown here.
                </p>
              </div>
              <div className="evals-meta-pills">
                <span className="pill font-mono">model: {summary.model}</span>
                <span className="pill">
                  generated_at: {formatGeneratedAt(snapshot.generated_at)}
                </span>
              </div>
            </div>
          </section>

          <section className="evals-cards-grid anim-fade-up" style={{ animationDelay: "0.05s" }} aria-label="Evaluation summary">
            {cards.map((card) => (
              <div key={card.label} className={`glass evals-card tone-${card.tone}`}>
                <div className="evals-card-label font-mono">{card.label}</div>
                <div className="evals-card-value font-mono">{card.value}</div>
                <div className="evals-card-sub">{card.sub}</div>
              </div>
            ))}
          </section>

          <section className="glass evals-table-card anim-fade-up" style={{ animationDelay: "0.1s" }}>
            <div className="evals-table-head">
              <div>
                <h2 className="font-display evals-section-title">Per-Intent Results</h2>
                <p className="evals-section-sub">
                  Showing {visibleRows.length} of {results.length} intents. Click any row to toggle{" "}
                  <code className="font-mono">final_message</code>.
                </p>
              </div>
              <div className="evals-filters" role="group" aria-label="Filter intents">
                <button
                  type="button"
                  className={`chip ${filter === "all" ? "selected" : ""}`}
                  onClick={() => setFilter("all")}
                >
                  All ({results.length})
                </button>
                <button
                  type="button"
                  className={`chip allergen ${filter === "failed" ? "selected" : ""}`}
                  onClick={() => setFilter("failed")}
                >
                  Failed ({failedCount})
                </button>
                <button
                  type="button"
                  className={`chip ok ${filter === "passed" ? "selected" : ""}`}
                  onClick={() => setFilter("passed")}
                >
                  Passed ({passedCount})
                </button>
              </div>
            </div>

            <div className="evals-table-scroll">
              <table className="evals-table">
                <thead>
                  <tr>
                    <th scope="col">intent_id</th>
                    <th scope="col">text</th>
                    <th scope="col">passed</th>
                    <th scope="col">reason</th>
                    <th scope="col">tool_calls</th>
                    <th scope="col">latency_ms</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleRows.map((row) => {
                    const reasons = getFailureReasons(row);
                    const isExpanded = expandedId === row.intent_id;
                    return (
                      <FragmentRow
                        key={row.intent_id}
                        row={row}
                        reasons={reasons}
                        isExpanded={isExpanded}
                        onToggle={() => setExpandedId(isExpanded ? null : row.intent_id)}
                      />
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        </main>
      </div>
    </>
  );
}

function FragmentRow({
  row,
  reasons,
  isExpanded,
  onToggle,
}: {
  row: EvalResultRow;
  reasons: string[];
  isExpanded: boolean;
  onToggle: () => void;
}) {
  return (
    <>
      <tr
        className={`evals-row ${row.passed ? "is-pass" : "is-fail"} ${isExpanded ? "is-expanded" : ""}`}
        onClick={onToggle}
        tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            onToggle();
          }
        }}
        aria-expanded={isExpanded}
      >
        <td className="font-mono evals-col-id">#{row.intent_id}</td>
        <td className="evals-col-text">{row.text}</td>
        <td>
          <span className={`pill ${row.passed ? "pill-ok" : "pill-danger"}`}>
            {row.passed ? <IconCheck size={12} /> : <IconX size={12} />}
            {row.passed ? "Pass" : "Fail"}
          </span>
        </td>
        <td className="evals-col-reason">
          {reasons.length > 0 ? (
            <span className="evals-reason-text">
              <IconShieldAlert size={13} style={{ flexShrink: 0 }} />
              {reasons.join(" · ")}
            </span>
          ) : (
            <span style={{ color: "var(--muted)" }}>—</span>
          )}
        </td>
        <td className="font-mono evals-col-num">{row.tool_calls}</td>
        <td className="font-mono evals-col-num">{row.latency_ms.toLocaleString("en-US")}</td>
      </tr>
      {isExpanded && (
        <tr className={`evals-detail-row ${row.passed ? "" : "is-fail"}`}>
          <td colSpan={6}>
            <div className="evals-detail-box">
              <div className="evals-detail-label font-mono">
                final_message · llm_calls: {row.llm_calls} · input_tokens: {row.input_tokens.toLocaleString("en-US")} · output_tokens: {row.output_tokens.toLocaleString("en-US")} · order_placed: {String(row.order_placed)}
              </div>
              <p className="evals-detail-msg">{row.final_message}</p>
            </div>
          </td>
        </tr>
      )}
    </>
  );
}
