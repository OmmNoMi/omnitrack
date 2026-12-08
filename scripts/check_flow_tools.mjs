#!/usr/bin/env node
// OmniTrack's Frappe Flow tools stay wired, optional and safe. Flow is replacing FAC as the way an
// assistant reaches OmniTrack (docs/OMNITRACK_FLOW_INTEGRATION.md), so it is held to the same rules:
//   - Flow is optional: the app installs, migrates and imports without it;
//   - the tools and agent appear on install, on migrate, when Flow is installed later and when its
//     first model is enabled, and go away on uninstall;
//   - only the lookup runs without asking; every tool that changes data waits for the person;
//   - a refused write is rolled back, because Flow commits the request after a tool fails.
// The behaviour is tested in omnitrack/tests/test_flow_tools.py; this guards the wiring around it.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (rel) => fs.readFileSync(path.join(root, rel), "utf8");
const problems = [];
const need = (file, src, re, what) => { if (!re.test(src)) problems.push(`${file}: ${what}`); };
const forbid = (file, src, re, what) => { if (re.test(src)) problems.push(`${file}: ${what}`); };
// A top-level Python function or class, up to the next one
const pyBlock = (src, head) => {
  const i = src.indexOf(head);
  if (i < 0) return "";
  const rest = src.slice(i + head.length);
  const m = rest.match(/\n(?:@frappe\.whitelist\(\)\n)?(?:def |class |[A-Z_]+ = )/);
  return head + (m ? rest.slice(0, m.index) : rest);
};

const FT = "omnitrack/flow_tools.py";
const ft = read(FT);
const HK = "omnitrack/hooks.py";
const hooks = read(HK);
const IN = "omnitrack/install.py";
const install = read(IN);

// 1. Flow is optional
need(FT, ft, /try:\n\tfrom flow import Tool\nexcept Exception:[^\n]*\n\tTool = None/, "flow is imported inside try, with Tool = None when it is missing");
forbid(HK, hooks, /^\s*required_apps\s*=.*flow/m, "Frappe Flow is never a required app");
for (const dir of ["omnitrack"]) {
  const walk = (d) => fs.readdirSync(path.join(root, d), { withFileTypes: true }).flatMap((e) =>
    e.isDirectory() ? (e.name === "__pycache__" || e.name === "tests" ? [] : walk(path.join(d, e.name))) : e.name.endsWith(".py") ? [path.join(d, e.name)] : []);
  for (const f of walk(dir)) {
    if (f === FT) continue;
    // Anywhere else, a bare "import flow" would break the app on a site without Flow
    forbid(f, read(f), /^(?:from flow(?:\.| )|import flow\b)/m, "imports flow outside flow_tools.py (only flow_tools.py may, inside try)");
  }
}
need(FT, pyBlock(ft, "def flow_ready("), /Tool is not None/, "flow_ready needs Flow's Tool");
need(FT, pyBlock(ft, "def flow_ready("), /"flow" in frappe\.get_installed_apps\(\)/, "flow_ready needs Flow installed on this site");
need(FT, pyBlock(ft, "def flow_ready("), /frappe\.db\.exists\("DocType", "Flow Tool"\)/, "flow_ready needs the Flow Tool DocType");
need(FT, pyBlock(ft, "def sync_flow("), /if not flow_ready\(\):\n\t\treturn\n\tsync_flow_tools\(\)/, "sync_flow does nothing without Flow");
need(FT, pyBlock(ft, "def on_flow_model_update("), /flow_ready\(\)/, "an enabled model syncs only when Flow is ready");
need(FT, pyBlock(ft, "def remove_flow_rows("), /if not frappe\.db\.exists\("DocType", "Flow Tool"\):\n\t\treturn/, "uninstall without Flow touches no Flow table");
need(IN, pyBlock(install, "def _ensure_flow("), /try:[\s\S]*sync_flow\(\)[\s\S]*except Exception:\n\t\tfrappe\.log_error\(/, "a failed Flow sync is logged and never stops install or migrate");

// 2. Wired in, and cleaned up
need(IN, pyBlock(install, "def after_install("), /_ensure_flow\(\)/, "after_install syncs Flow");
need(IN, pyBlock(install, "def after_migrate("), /_ensure_flow\(\)/, "after_migrate syncs Flow");
need(IN, pyBlock(install, "def before_uninstall("), /remove_flow_rows\(\)/, "before_uninstall removes OmniTrack's Flow rows");
need(HK, hooks, /^before_uninstall = "omnitrack\.install\.before_uninstall"/m, "before_uninstall is registered");
need(HK, hooks, /^after_app_install = "omnitrack\.flow_tools\.after_app_install"/m, "Flow installed later gets the tools (after_app_install)");
need(HK, hooks, /"Flow Model": \{\n\t\t"on_update": "omnitrack\.flow_tools\.on_flow_model_update"/, "the first enabled Flow Model creates the agent");
need(FT, pyBlock(ft, "def after_app_install("), /if app_name == "flow":/, "after_app_install acts only for Flow");

// 3. Only the lookup runs without asking
const specs = pyBlock(ft, "SPECS = [");
need(FT, specs, /\("omnitrack_lookup", "OmniTrack Lookup", LOOKUP_DESCRIPTION, _lookup_schema, omnitrack_lookup_run, False\)/, "the lookup is the one tool that runs without asking");
for (const fn of ["omnitrack_session_run", "omnitrack_schedule_run", "omnitrack_tasks_run"]) {
  need(FT, specs, new RegExp(`${fn}, True,`), `${fn} waits for the person (requires_confirmation)`);
}
const lookup = pyBlock(ft, "LOOKUP_ACTIONS = {");
const writes = [pyBlock(ft, "SESSION_WRITES = ("), pyBlock(ft, "SCHEDULE_WRITES = ("), pyBlock(ft, "TASK_WRITES = (")].join("\n");
for (const [, action] of writes.matchAll(/"([a-z_]+)"/g)) {
  forbid(FT, lookup, new RegExp(`"${action}"`), `the lookup never runs the write '${action}'`);
}
need(FT, pyBlock(ft, "def _build("), /confirm_prompt=confirm_prompt if spec\["requires_confirmation"\]/, "a tool that asks shows the person what will be saved");
need(FT, pyBlock(ft, "def sync_flow_tools("), /"requires_confirmation": int\(spec\["requires_confirmation"\]\)/, "the Flow Tool row keeps asking (Flow reads it from the row, not the code)");

// 4. A refused write changes nothing
const run = pyBlock(ft, "def _run_write(");
need(FT, run, /frappe\.db\.savepoint\(/, "a write runs inside a savepoint");
need(FT, run, /frappe\.db\.rollback\(save_point=/, "a refused write rolls back to the savepoint");
need(FT, run, /before_commit\.add\(/, "a commit inside the write is noticed (the savepoint is gone after it)");

if (problems.length) {
  console.error("FAIL: Flow tools:\n  " + problems.join("\n  "));
  process.exit(1);
}
console.log("OK: the Flow tools stay optional, appear and go with the app, ask before every change and roll back a refusal");
