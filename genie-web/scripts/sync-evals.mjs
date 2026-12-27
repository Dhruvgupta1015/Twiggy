import { execSync } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const webDir = path.resolve(scriptDir, "..");
const repoRoot = path.resolve(webDir, "..");
const sourcePath = path.join(repoRoot, "evals", "results.json");
const outDir = path.join(webDir, "public", "evals");
const destPath = path.join(outDir, "results.json");
const metaPath = path.join(outDir, "snapshot-meta.json");

if (!existsSync(sourcePath)) {
  console.error(`sync-evals: source file not found: ${sourcePath}`);
  process.exit(1);
}

let sourceCommit = "unknown";
try {
  sourceCommit = execSync("git rev-parse --short HEAD", {
    cwd: repoRoot,
    encoding: "utf8",
    stdio: ["ignore", "pipe", "ignore"],
  }).trim();
} catch {
  sourceCommit = "unknown";
}

mkdirSync(outDir, { recursive: true });
copyFileSync(sourcePath, destPath);
writeFileSync(
  metaPath,
  `${JSON.stringify({ source_commit: sourceCommit, source_path: "evals/results.json" }, null, 2)}\n`,
  "utf8",
);

console.log(`sync-evals: copied evals/results.json -> public/evals/results.json (commit ${sourceCommit})`);
