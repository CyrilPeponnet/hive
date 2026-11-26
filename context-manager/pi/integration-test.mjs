#!/usr/bin/env node
// Integration test for the Pi context-manager extension.
//
// It drives the REAL compiled extension with a mock `pi` (a `pi.on` recorder)
// against a REAL hive, so it exercises the whole record path — hooks -> captures
// -> consolidate() -> `hive flush` -> verify -> write -> supersession — plus the
// byte-stable prefix invariant. It needs Node, `tsc`, and the repo's `hive`
// (.venv/bin/hive). It does NOT need a live LLM provider.
//
// Run:  node context-manager/pi/integration-test.mjs
import { mkdtempSync, writeFileSync, mkdirSync, existsSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { execFile } from "node:child_process";

const here = dirname(fileURLToPath(import.meta.url));
const repo = join(here, "..", "..");
const HIVE_BIN = join(repo, ".venv", "bin", "hive");
const EXT = join(here, "context-manager.ts");
const PI_TYPES = "/opt/homebrew/lib/node_modules/@earendil-works/pi-coding-agent/dist/index.d.ts";

if (!existsSync(HIVE_BIN)) { console.error(`no hive at ${HIVE_BIN} (create the .venv first)`); process.exit(2); }

const base = mkdtempSync(join(tmpdir(), "hive-ectest-"));
const out = join(base, "out");
const HIVE = join(base, "hive");
const CWD = join(base, "work");
mkdirSync(out, { recursive: true });
mkdirSync(CWD, { recursive: true });
mkdirSync(HIVE, { recursive: true });
writeFileSync(join(CWD, "config.yaml"), "CACHE_HOST: cache-02.payments.internal:6381\n");

const run = (file, args, opts = {}) => new Promise((res, rej) =>
  execFile(file, args, { cwd: HIVE, env: { ...process.env, HIVE_HOME: HIVE, PATH: dirname(HIVE_BIN) + ":" + process.env.PATH }, maxBuffer: 1 << 24, ...opts },
    (e, so) => (e ? rej(e) : res(so))));

// 1) compile the extension to ESM JS in a temp dir (type-only pi import, so no runtime dep)
const shims = `declare const process: { env: Record<string, string | undefined> };
declare module "node:child_process" {
  export function execFile(f: string, a: string[], o: any, cb: (e: Error | null, so: string, se: string) => void): void;
  export function spawn(f: string, a: string[], o: any): any;
}`;
writeFileSync(join(base, "shims.d.ts"), shims);
writeFileSync(join(base, "tsconfig.json"), JSON.stringify({
  compilerOptions: { target: "es2022", module: "esnext", moduleResolution: "bundler", outDir: out,
    rootDir: here, skipLibCheck: true, strict: true, declaration: false,
    paths: { "@earendil-works/pi-coding-agent": [PI_TYPES] } },
  files: [join(base, "shims.d.ts"), EXT],
}, null, 1));
writeFileSync(join(out, "package.json"), '{"type":"module"}');
const tsc = await new Promise((res) => execFile("tsc", ["-p", join(base, "tsconfig.json")], (e) => res(!!e)));
if (tsc) { console.error("extension failed to type-check/compile — see tsc output"); process.exit(1); }

// 2) env MUST be set before importing the extension (it snapshots HIVE_ENV at load)
process.env.HIVE_PATH = HIVE;
process.env.HIVE_CWD = CWD;
process.env.HIVE_PROJECT = "payments";
process.env.PATH = dirname(HIVE_BIN) + ":" + process.env.PATH;

await run(HIVE_BIN, ["init"], { cwd: CWD });
const { default: contextManager } = await import(join(out, "context-manager.js"));
const hooks = {}, commands = {};
contextManager({ on: (n, h) => (hooks[n] = h), registerCommand: (n, d) => (commands[n] = d) });

let pass = 0, fail = 0;
const check = (name, cond) => { cond ? (pass++, console.log("  ok  " + name)) : (fail++, console.log("  FAIL " + name)); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(pred, timeout = 20000) {
  const end = Date.now() + timeout;
  while (Date.now() < end) { if (await pred()) return true; await sleep(250); }
  return await pred();
}
const capFile = (key) => join(HIVE, key + ".md");
const settled = (pct) => hooks.agent_settled({}, { getContextUsage: () => ({ tokens: 1, contextWindow: 100, percent: pct }) });
const read = (p) => {
  writeFileSync(join(CWD, p), p + "\n");
  const id = "t" + Math.random().toString(36).slice(2);
  return hooks.tool_execution_start({ toolCallId: id, toolName: "read", args: { path: p } })
    .then(() => hooks.tool_execution_end({ toolCallId: id, toolName: "read", result: "ok", isError: false }));
};

try {
  console.log("(a) prefix byte-stability (the KV-cache-relevant invariant)");
  const c1 = await hooks.context({ messages: [] });
  const c2 = await hooks.context({ messages: [] });
  check("context() leads with Hive's notes in the conversation, not the system prompt",
    c1.messages[0].role === "custom" && c1.messages[0].customType === "hive");
  check("prefix is byte-identical across calls", c2.messages[0].content === c1.messages[0].content);

  console.log("(b) capture-count trigger (8) -> consolidate() -> hive flush -> writes");
  for (let i = 0; i < 8; i++) await read(`file${i}.py`);
  check("all 8 captures landed in the hive (batch trigger fired)",
    await until(() => [0,1,2,3,4,5,6,7].every((i) => existsSync(capFile(`file${i}.py`)))));

  console.log("(c) agent_settled size-signal (percent >= 70) -> consolidate()");
  await read("signal.py");
  await settled(83);
  check("size-signal consolidated the pending capture", await until(() => existsSync(capFile("signal.py"))));

  console.log("(d) size-signal BELOW threshold does NOT trigger");
  await read("quiet.py");
  await settled(8);
  await sleep(700);
  check("below-threshold settle left the capture un-flushed", !existsSync(capFile("quiet.py")));

  console.log("(e) supersession: same key across two passes -> one item, not a duplicate");
  for (let k = 0; k < 2; k++) { await read("dup.py"); await settled(90); }
  await until(() => existsSync(capFile("dup.py")));
  check("one item for the stable key after two passes", existsSync(capFile("dup.py")) && !existsSync(capFile("dup.py.md.md")));

  console.log("(f) session_before_compact is the safety net (flushes tail + returns summary)");
  await read("tail.py");
  const comp = await hooks.session_before_compact({ preparation: { firstKeptEntryId: "entry-1", tokensBefore: 99999 } });
  check("returns a compaction summary", comp && comp.compaction && comp.compaction.firstKeptEntryId === "entry-1");
  check("safety net flushed the remaining tail capture", await until(() => existsSync(capFile("tail.py"))));
  check("wrote the checkpoint", existsSync(join(HIVE, "_checkpoints", "payments.md")));

  console.log("(g) timer backstop (setInterval) flushes a lone capture (separate process, short interval)");
  const probe = await new Promise((res) =>
    execFile("node", [join(here, "timer-probe.mjs"), join(out, "context-manager.js"), HIVE_BIN], { cwd: here, env: { ...process.env } },
      (e, so) => { process.stdout.write(so); res(e ? (e.code ?? 1) : 0); }));
  check("timer backstop flushed the lone capture", probe === 0);
} finally {
  // best-effort: a `hive` child may still be writing to the temp dir
  try { rmSync(base, { recursive: true, force: true }); } catch { /* leave it in $TMPDIR */ }
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
