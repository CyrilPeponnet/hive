#!/usr/bin/env node
// Timer-backstop probe: a separate process (so it can use a short interval without
// disturbing the main integration scenarios) that starts a session, adds ONE capture
// (below the batch threshold, no size-signal), and confirms the setInterval backstop
// flushes it. Args: <path to compiled context-manager.js> <path to hive binary>.
import { mkdtempSync, writeFileSync, mkdirSync, existsSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { execFile } from "node:child_process";

const ext = process.argv[2];
const HIVE_BIN = process.argv[3];
if (!ext || !HIVE_BIN) { console.error("usage: timer-probe.mjs <compiled-ext> <hive-bin>"); process.exit(2); }

const base = mkdtempSync(join(tmpdir(), "hive-timer-"));
const HIVE = join(base, "hive"), CWD = join(base, "work");
mkdirSync(HIVE, { recursive: true }); mkdirSync(CWD, { recursive: true });
writeFileSync(join(CWD, "timer.py"), "T = 1\n");

process.env.HIVE_PATH = HIVE; process.env.HIVE_CWD = CWD; process.env.HIVE_PROJECT = "timer";
process.env.HIVE_CM_INTERVAL_MS = "150"; // short interval for the test
process.env.PATH = dirname(HIVE_BIN) + ":" + process.env.PATH;

const run = (a, o = {}) => new Promise((res, rej) =>
  execFile(HIVE_BIN, a, { cwd: HIVE, env: { ...process.env, HIVE_HOME: HIVE }, ...o }, (e, s) => (e ? rej(e) : res(s))));

await run(["init"], { cwd: CWD });
const { default: cm } = await import(ext);
const hooks = {};
cm({ on: (n, h) => (hooks[n] = h), registerCommand: () => {} });
await hooks.session_start({}); // starts the timer backstop

// one capture: below the batch threshold, no size-signal — only the timer can flush it
const id = "t0";
await hooks.tool_execution_start({ toolCallId: id, toolName: "read", args: { path: "timer.py" } });
await hooks.tool_execution_end({ toolCallId: id, toolName: "read", result: "ok", isError: false });

const end = Date.now() + 6000;
while (Date.now() < end && !existsSync(join(HIVE, "timer.py.md"))) await new Promise((r) => setTimeout(r, 150));
const ok = existsSync(join(HIVE, "timer.py.md"));
console.log(ok ? "TIMER-OK" : "TIMER-FAIL");
try { rmSync(base, { recursive: true, force: true }); } catch { /* best-effort */ }
process.exit(ok ? 0 : 1);
