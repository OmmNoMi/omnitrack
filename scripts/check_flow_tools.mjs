#!/usr/bin/env node
// OmniTrack reaches Frappe Flow Frappe's own way, and asks before it changes anything:
//   - the tools and the agent are listed in Frappe's hooks (flow_tools, flow_agents); Frappe writes
//     and refreshes the rows, so OmniTrack has no sync of its own;
//   - only flow_tools.py imports Flow, so the app still loads on a Frappe without it;
//   - only the lookup runs without asking; every tool that changes data waits for the person;
//   - uninstall takes our rows out, which Frappe leaves behind;
//   - the old assistant app's hooks and tool classes do not come back.
// The behaviour is tested in omnitrack/tests/test_flow_tools.py; this guards the wiring around it.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (rel) => fs.readFileSync(path.join(root, rel), "utf8");
const problems = [];
const need = (file, src, re, what) => { if (!re.test(src)) problems.push(`${file}: ${what}`); };
const forbid = (file, src, re, what) => { if (re.test(src)) problems.push(`${file}: ${what}`); };
const FT = "omnitrack/flow_tools.py";
const ft = read(FT);
const HK = "omnitrack/hooks.py";
const hooks = read(HK);
const IN = "omnitrack/install.py";
const install = read(IN);

// 1. Frappe's hooks, and nothing of our own beside them
const listed = (hooks.match(/^flow_tools = \[([\s\S]*?)^\]/m) || ["", ""])[1];
const objects = [...ft.matchAll(/^([a-z_]+) = Tool\(\n([\s\S]*?)^\)/gm)];
if (!objects.length) problems.push(`${FT}: defines no Tool`);
for (const [, name] of objects) {
  need(HK, listed, new RegExp(`"omnitrack\\.flow_tools\\.${name}"`), `the ${name} tool is listed in flow_tools`);
}
need(HK, hooks, /^flow_agents = \["omnitrack\.flow_tools\.agents"\]/m, "the agent is listed in flow_agents");
forbid(HK, hooks, /^\s*required_apps\s*=.*flow/m, "Flow is part of Frappe, never a required app");
const walk = (d) => fs.readdirSync(path.join(root, d), { withFileTypes: true }).flatMap((e) =>
  e.isDirectory() ? (e.name === "__pycache__" || e.name === "tests" ? [] : walk(path.join(d, e.name))) : e.name.endsWith(".py") ? [path.join(d, e.name)] : []);
for (const f of walk("omnitrack")) {
  const src = read(f);
  if (f !== FT) forbid(f, src, /^\s*(?:from|import) (?:frappe\.flow|omnitrack\.flow_tools)\b|^\s*from omnitrack import .*\bflow_tools\b/m, "imports Flow outside flow_tools.py (the app must load without it)");
  forbid(f, src, /^\s*(?:from|import) flow\b/m, "imports the old separate flow app; use frappe.flow");
  forbid(f, src, /"doctype": "Flow (?:Tool|Agent)"|new_doc\("Flow (?:Tool|Agent)"/, "writes Flow rows by hand; Frappe does it from the hooks");
  forbid(f, src, /frappe_assistant_core|assistant_tools|fac_tools|BaseTool/, "goes back to the old assistant app; its tools are in flow_tools.py");
}

// 2. Only the lookup runs without asking
for (const [, name, body] of objects) {
  if (name === "lookup") { forbid(FT, body, /requires_confirmation/, "the lookup is the one tool that runs without asking"); continue; }
  need(FT, body, /^\trequires_confirmation=True,/m, `the ${name} tool waits for the person (requires_confirmation)`);
  need(FT, body, /^\tconfirm_prompt=confirm_prompt,/m, `the ${name} tool shows the person what will be saved`);
}
forbid(FT, ft, /auto_approve=True/, "the agent never approves for the person");
const lookup = (ft.match(/^LOOKUP_ACTIONS = \{[\s\S]*?^\}/m) || [""])[0];
for (const [, list] of ft.matchAll(/^[A-Z]+_WRITES = \(([^)]*)\)/gm)) {
  for (const [, action] of list.matchAll(/"([a-z_]+)"/g)) forbid(FT, lookup, new RegExp(`"${action}"`), `the lookup never runs the write '${action}'`);
}

// 3. Cleaned up on uninstall
need(HK, hooks, /^before_uninstall = "omnitrack\.install\.before_uninstall"/m, "before_uninstall is registered");
need(IN, install, /def before_uninstall\(\):\n\t_remove_flow_rows\(\)/, "before_uninstall removes OmniTrack's Flow rows");

if (problems.length) {
  console.error("FAIL: Flow tools:\n  " + problems.join("\n  "));
  process.exit(1);
}
console.log("OK: the Flow tools come from Frappe's hooks, ask before every change and go with the app");
