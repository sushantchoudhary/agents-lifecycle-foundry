#!/usr/bin/env node
/**
 * Audit .cursor/skills/microsoft-foundry/ for broken links, missing sub-skills,
 * and lifecycle inconsistencies.
 *
 * - Static mode (default): fast, no API key — verifies markdown file links on disk.
 * - SDK mode (--semantic): Cursor local agent reviews workflow consistency and gaps
 *   that static checks cannot catch.
 *
 * Usage:
 *   npm run audit:skills              # static link check
 *   npm run audit:skills -- --semantic  # static + Cursor SDK semantic audit
 *
 * Requires CURSOR_API_KEY for --semantic. Get one at https://cursor.com/dashboard/cloud-agents
 *
 * Exit codes: 0 = clean, 1 = startup/auth failure, 2 = issues found or run error
 */
import { Agent, CursorAgentError } from "@cursor/sdk";
import { readdirSync, readFileSync, statSync, writeFileSync, mkdirSync } from "node:fs";
import { join, dirname, resolve, relative } from "node:path";

const SKILLS_ROOT = ".cursor/skills/microsoft-foundry";
const REPORT_PATH = join("eval", "results", "skills-audit.md");

const SEMANTIC_PROMPT = `You are auditing the Microsoft Foundry Cursor skill library in this repository.

Scope: every file under \`${SKILLS_ROOT}/\` (SKILL.md frontmatter, sub-skill docs, references/).

The static link checker already ran. Focus on issues static tools miss:

## Sub-skill coverage gaps
Compare \`${SKILLS_ROOT}/SKILL.md\` sub-skill table vs files that exist.
Flag sub-skills listed in the table with no corresponding doc, and docs with no table entry.

## Lifecycle / workflow inconsistencies
Check that workflow tables in SKILL.md and sub-skills (create → deploy → invoke → observe, etc.)
match the actual linked files and don't contradict each other.

## Recommendations
Top 3 concrete fixes, ordered by impact.

Rules:
- Read files on disk; do not guess paths.
- Only report verified issues with evidence.
- If no issues in a section, write "None found."
- Keep the full report under 80 lines.`;

interface BrokenLink {
  source: string;
  target: string;
  reason: string;
}

function collectMarkdownFiles(dir: string): string[] {
  const files: string[] = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) files.push(...collectMarkdownFiles(full));
    else if (entry.name.endsWith(".md")) files.push(full);
  }
  return files;
}

function resolveMarkdownLink(sourceFile: string, href: string): string | null {
  if (/^(https?:|mailto:|vscode:|#)/.test(href)) return null;
  const withoutAnchor = href.split("#")[0];
  if (!withoutAnchor) return null;
  const base = dirname(sourceFile);
  const candidate = resolve(base, withoutAnchor);
  if (statSync(candidate, { throwIfNoEntry: false })?.isFile()) return candidate;
  const withMd = candidate.endsWith(".md") ? candidate : `${candidate}.md`;
  if (statSync(withMd, { throwIfNoEntry: false })?.isFile()) return withMd;
  return candidate;
}

function findBrokenLinks(root: string): BrokenLink[] {
  const broken: BrokenLink[] = [];
  const files = collectMarkdownFiles(root);

  for (const file of files) {
    const content = readFileSync(file, "utf-8");
    const linkRe = /\[([^\]]*)\]\(([^)]+)\)/g;
    let match: RegExpExecArray | null;
    while ((match = linkRe.exec(content)) !== null) {
      const href = match[2].trim();
      const resolved = resolveMarkdownLink(file, href);
      if (resolved === null) continue;
      if (!statSync(resolved, { throwIfNoEntry: false })?.isFile()) {
        broken.push({
          source: relative(process.cwd(), file),
          target: href,
          reason: "file not found",
        });
      }
    }
  }
  return broken;
}

function formatStaticReport(broken: BrokenLink[]): string {
  const lines = [
    "# Foundry Skills Audit",
    "",
    "## Summary",
    broken.length === 0
      ? "Static link check: **healthy** — no broken relative links under `.cursor/skills/microsoft-foundry/`."
      : `Static link check: **needs attention** — ${broken.length} broken relative link(s) found.`,
    "",
    "## Broken or missing links (static)",
  ];
  if (broken.length === 0) {
    lines.push("None found.");
  } else {
    for (const b of broken) {
      lines.push(`- \`${b.source}\` → \`${b.target}\` (${b.reason})`);
    }
  }
  return lines.join("\n");
}

async function runSemanticAudit(apiKey: string, staticReport: string): Promise<string> {
  const result = await Agent.prompt(
    `${SEMANTIC_PROMPT}\n\nStatic check results for context:\n${staticReport}`,
    {
      apiKey,
      model: { id: "composer-2" },
      local: { cwd: process.cwd(), settingSources: [] },
    }
  );

  if (result.status === "error") {
    throw new Error("SDK run ended with status=error");
  }
  return result.result?.trim() ?? "(no output from agent)";
}

async function main() {
  const semantic = process.argv.includes("--semantic");
  const skillsPath = join(process.cwd(), SKILLS_ROOT);

  console.log(`[audit:skills] scanning ${SKILLS_ROOT}/`);

  const broken = findBrokenLinks(skillsPath);
  let report = formatStaticReport(broken);

  if (semantic) {
    const apiKey = process.env.CURSOR_API_KEY;
    if (!apiKey) {
      console.error("Missing CURSOR_API_KEY for --semantic. Static results still available.");
      process.exit(1);
    }
    console.log("[audit:skills] running semantic audit via Cursor SDK local agent...");
    try {
      const semanticReport = await runSemanticAudit(apiKey, report);
      report += "\n\n---\n\n## Semantic audit (Cursor SDK)\n\n" + semanticReport;
    } catch (err) {
      if (err instanceof CursorAgentError) {
        console.error(`[audit:skills] SDK startup failed: ${err.message}`);
        process.exit(err.isRetryable ? 75 : 1);
      }
      console.error(`[audit:skills] SDK run failed: ${err instanceof Error ? err.message : err}`);
      process.exit(2);
    }
  }

  mkdirSync(dirname(REPORT_PATH), { recursive: true });
  writeFileSync(REPORT_PATH, report + "\n", "utf-8");

  console.log(`\n${report}\n`);
  console.log(`[audit:skills] report → ${REPORT_PATH}`);

  const hasBrokenLinks = broken.length > 0;
  const hasSemanticIssues =
    semantic && /gap|inconsist|needs attention|broken/i.test(report.split("Semantic audit")[1] ?? "");

  process.exit(hasBrokenLinks || hasSemanticIssues ? 2 : 0);
}

main();
