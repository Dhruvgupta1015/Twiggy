import { execSync } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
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

const rawJson = readFileSync(sourcePath, "utf8");
const parsed = JSON.parse(rawJson);
const evalGeneratedAt = typeof parsed.generated_at === "string" ? parsed.generated_at : "unknown";

function gitShort(cmd) {
  try {
    return (
      execSync(cmd, {
        cwd: repoRoot,
        encoding: "utf8",
        stdio: ["ignore", "pipe", "ignore"],
      }).trim() || "unknown"
    );
  } catch {
    return "unknown";
  }
}

// Pass the eval run commit explicitly: git log returns the last commit that touched results.json, which can be the publish commit.
let evalSourceCommit;
if (process.env.EVAL_SOURCE_COMMIT !== undefined) {
  const candidate = process.env.EVAL_SOURCE_COMMIT.trim();
  if (!/^[0-9a-f]{7,40}$/.test(candidate)) {
    console.error(`sync-evals: invalid EVAL_SOURCE_COMMIT "${candidate}" (expected /^[0-9a-f]{7,40}$/)`);
    process.exit(1);
  }
  evalSourceCommit = candidate;
} else {
  evalSourceCommit = gitShort("git log -1 --format=%h -- evals/results.json");
}
const snapshotCopiedAtCommit = gitShort("git rev-parse --short HEAD");

mkdirSync(outDir, { recursive: true });
copyFileSync(sourcePath, destPath);
writeFileSync(
  metaPath,
  `${JSON.stringify(
    {
      eval_generated_at: evalGeneratedAt,
      eval_source_commit: evalSourceCommit,
      snapshot_copied_at_commit: snapshotCopiedAtCommit,
      source_path: "evals/results.json",
    },
    null,
    2,
  )}\n`,
  "utf8",
);

console.log(
  `sync-evals: copied evals/results.json -> public/evals/results.json (eval commit ${evalSourceCommit}, copied at ${snapshotCopiedAtCommit})`,
);
