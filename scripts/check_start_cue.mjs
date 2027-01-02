#!/usr/bin/env node
// Starting from an alert. Only a Start button starts a session: opening the reminder offers one.
// The page does the starting, never over an open session, and every method the service worker or
// the pages call exists on the server (the Start button once called one that did not).
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { useStartFromAlert } from "../src/composables/useStartFromAlert.js";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (p) => fs.readFileSync(path.join(root, p), "utf8");
const problems = [];
const need = (ok, what) => { if (!ok) problems.push(what); };

const page = ({ tracking = "", remote = null, blocks = [], later = null, offline = false } = {}) => {
  const did = [];
  const w = {
    isTracking: { value: !!tracking }, trackerBlockName: { value: tracking === "free" ? null : tracking || null },
    workBlocks: { value: blocks }, selectedEmployee: { value: "me" }, _errText: (e) => e.message,
    postJSON: async (m) => { if (offline) throw new Error("offline"); did.push(m); return remote; },
    reconcileActiveSession: (s) => { w.isTracking.value = true; w.trackerBlockName.value = s.trackerBlockName || null; did.push("adopt"); },
    fetchWorkstationData: async () => { did.push("fetch"); if (later) w.workBlocks.value = later; },
    openSessionCard: () => did.push("card"), startFocusBlock: (b) => did.push("block " + b.name),
    showToast: (msg, type, opts) => { did.push(opts && opts.action ? "offer" : "toast " + type); w.toast = opts; },
  };
  return { did, w, ...useStartFromAlert(w) };
};
const acted = (p) => p.did.filter((d) => d !== "get_active_session").join();

let p = page(); await p.startFromAlert();
need(acted(p) === "card", "Start with no block starts a session");
p = page({ blocks: [{ name: "B1" }] }); await p.startFromAlert("B1");
need(acted(p) === "block B1", "Start on a block starts that block");
p = page({ later: [{ name: "B1" }] }); await p.startFromAlert("B1");
need(acted(p) === "fetch,block B1", "a block not loaded yet is loaded first");
p = page(); await p.startFromAlert("gone");
need(acted(p) === "fetch,toast warning", "a block that is gone says so");
p = page({ tracking: "B1", blocks: [{ name: "B1" }] }); await p.startFromAlert("B1");
need(acted(p) === "card", "Start on the block already running never stops it");
p = page({ remote: { status: "active", trackerBlockName: "B1" }, blocks: [{ name: "B1" }] }); await p.startFromAlert("B1");
need(acted(p) === "adopt,card", "a session running on another device is joined, not replaced");
p = page({ offline: true }); await p.startFromAlert();
need(acted(p) === "toast warning", "a start that failed says so");
p = page(); await p.offerStart({ title: "x" });
await new Promise((r) => setTimeout(r, 5));
need(acted(p) === "offer", "opening the reminder only offers a start");
p.w.toast.action.onClick(); await new Promise((r) => setTimeout(r, 5));
need(acted(p) === "offer,card", "the offer's button starts");
p = page({ remote: { status: "active" } }); await p.offerStart();
need(acted(p) === "adopt", "nothing is offered over a running session");

const clock = read("omnitrack/api/stopwatch.py");
need(/wrote_before = frappe\.db\.transaction_writes\n\tfor tries_left in [\s\S]{0,160}?except frappe\.QueryDeadlockError:[\s\S]{0,160}?if wrote_before or not tries_left:\n\t+raise\n\t+frappe\.db\.rollback\(\)/.test(clock),
  "stopwatch.py: a save refused by the database is repeated, unless the request wrote something first");

const sw = read("omnitrack/public/sw.js");
need((sw.match(/isStartCue\) \{/g) || []).length === 2, "sw.js: both the push and the page's alert give start_cue a Start session button");
const eod = read("src/composables/useWorkstationEod.js");
for (const [name, call] of [["start_block", "startFromAlert(blockParam)"], ["start", "startFromAlert()"], ["start_cue", "offerStart"]]) {
  const at = eod.indexOf(`urlParams.get('action') === '${name}'`);
  need(at > 0 && eod.slice(at, at + 200).includes(call), `useWorkstationEod.js: ?action=${name} leads to ${call}`);
}

need(/'START_CUE_FOCUS'/.test(sw) && /=== 'START_CUE_FOCUS'\) \{\s*offerStart\(\);/.test(eod), "opening the reminder with OmniTrack already open offers a start too");

// ROADMAP "Alerts with OmniTrack closed": still to be built, and the page ignores the refusal
const NOT_BUILT = ["register_push_subscription"];
// Every omnitrack.api method named in the worker and the pages is defined in the API package
const api = [];
const walk = (d, re, out) => { for (const e of fs.readdirSync(d, { withFileTypes: true })) { const f = path.join(d, e.name); if (e.isDirectory()) walk(f, re, out); else if (re.test(e.name)) out.push(f); } return out; };
for (const f of walk(path.join(root, "omnitrack/api"), /\.py$/, [])) for (const m of fs.readFileSync(f, "utf8").matchAll(/^def (\w+)/gm)) api.push(m[1]);
for (const f of [path.join(root, "omnitrack/public/sw.js"), ...walk(path.join(root, "src"), /\.(js|vue)$/, [])]) {
  const src = fs.readFileSync(f, "utf8");
  for (const m of src.matchAll(/api\/method\/omnitrack\.api\.(\w+)|postJSON\(\s*['"](\w+)['"]/g)) {
    const name = m[1] || m[2];
    need(api.includes(name) || NOT_BUILT.includes(name), `${path.relative(root, f)}: calls omnitrack.api.${name}, which does not exist`);
  }
}

if (problems.length) {
  console.error("FAIL: start from an alert\n" + problems.map((x) => "  - " + x).join("\n"));
  process.exit(1);
}
console.log("SUCCESS: an alert's Start button starts, and nothing else does.");
