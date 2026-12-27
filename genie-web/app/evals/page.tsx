import { readFile } from "node:fs/promises";
import path from "node:path";
import type { Metadata } from "next";
import { EvalsView, type EvalSnapshot } from "@/components/EvalsView";

export const metadata: Metadata = {
  title: "Eval Dashboard — Twiggy Genie",
  description: "Static snapshot of Twiggy Genie's evaluation results from evals/results.json.",
};

interface SnapshotMeta {
  eval_generated_at?: string;
  eval_source_commit?: string;
  snapshot_copied_at_commit?: string;
}

async function loadSnapshot(): Promise<{
  snapshot: EvalSnapshot;
  evalGeneratedAt: string;
  evalSourceCommit: string;
}> {
  const evalsDir = path.join(process.cwd(), "public", "evals");
  const raw = await readFile(path.join(evalsDir, "results.json"), "utf8");
  const snapshot = JSON.parse(raw) as EvalSnapshot;

  let evalGeneratedAt = snapshot.generated_at;
  let evalSourceCommit = "unknown";
  try {
    const metaRaw = await readFile(path.join(evalsDir, "snapshot-meta.json"), "utf8");
    const meta = JSON.parse(metaRaw) as SnapshotMeta;
    if (typeof meta.eval_generated_at === "string" && meta.eval_generated_at.trim()) {
      evalGeneratedAt = meta.eval_generated_at.trim();
    }
    if (typeof meta.eval_source_commit === "string" && meta.eval_source_commit.trim()) {
      evalSourceCommit = meta.eval_source_commit.trim();
    }
  } catch {
    evalSourceCommit = "unknown";
  }

  return { snapshot, evalGeneratedAt, evalSourceCommit };
}

export default async function EvalsPage() {
  const { snapshot, evalGeneratedAt, evalSourceCommit } = await loadSnapshot();
  return (
    <EvalsView
      snapshot={snapshot}
      evalGeneratedAt={evalGeneratedAt}
      evalSourceCommit={evalSourceCommit}
    />
  );
}
