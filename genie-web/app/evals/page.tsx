import { readFile } from "node:fs/promises";
import path from "node:path";
import type { Metadata } from "next";
import { EvalsView, type EvalSnapshot } from "@/components/EvalsView";

export const metadata: Metadata = {
  title: "Eval Dashboard — Twiggy Genie",
  description: "Static snapshot of Twiggy Genie's evaluation results from evals/results.json.",
};

interface SnapshotMeta {
  source_commit?: string;
}

async function loadSnapshot(): Promise<{ snapshot: EvalSnapshot; sourceCommit: string }> {
  const evalsDir = path.join(process.cwd(), "public", "evals");
  const raw = await readFile(path.join(evalsDir, "results.json"), "utf8");
  const snapshot = JSON.parse(raw) as EvalSnapshot;

  let sourceCommit = "unknown";
  try {
    const metaRaw = await readFile(path.join(evalsDir, "snapshot-meta.json"), "utf8");
    const meta = JSON.parse(metaRaw) as SnapshotMeta;
    if (typeof meta.source_commit === "string" && meta.source_commit.trim()) {
      sourceCommit = meta.source_commit.trim();
    }
  } catch {
    sourceCommit = "unknown";
  }

  return { snapshot, sourceCommit };
}

export default async function EvalsPage() {
  const { snapshot, sourceCommit } = await loadSnapshot();
  return <EvalsView snapshot={snapshot} sourceCommit={sourceCommit} />;
}
