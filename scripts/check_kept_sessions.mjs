#!/usr/bin/env node
// Starting the next session never costs the last one: it is kept on the server before this page
// lets go of it, and a kept session is logged once.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { ref } from "vue";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (p) => fs.readFileSync(path.join(root, p), "utf8");
const problems = [];
const need = (ok, what) => { if (!ok) problems.push(what); };

const warn = console.warn;
console.warn = () => {};   // onMounted outside a component
const { useWorkstationKeptSessions, keptEntryForm } = await import("../src/composables/useWorkstationKeptSessions.js");

const run = async ({ reply, tracking = true, press = 1 }) => {
  const log = [];
  const note = (name) => (...a) => { log.push(name); return a; };
  const w = {
    _errText: (e) => String((e && e.message) || e), currentSessionCopy: () => ({ startTime: 1000, sessionNotesList: [...w.sessionNotesList.value] }),
    isTracking: ref(tracking), newSessionPoint: ref("half a line"), openEntryPanel: note("entry"), openSessionCard: note("start"),
    parking: { parkedAt: ref(0) },
    postJSON: async (m, body) => { log.push(m); w.sent = body; if (reply instanceof Error) throw reply; return reply; },
    putSessionDown: () => { log.push("down"); w.isTracking.value = false; }, restoreActiveSession: note("adopt"),
    selectedProject: ref("OLD"), sessionNotesList: ref(["one"]), setLastLocalStop: note("x"), setStoppingSession: note("x"),
    showInactivityModal: ref(true), showSessionEndedModal: ref(true), showToast: (t, kind) => log.push("toast:" + kind), workBlocks: ref([])
  };
  globalThis.fetch = async () => ({ ok: true, json: async () => ({ message: [] }) });
  useWorkstationKeptSessions(w);
  await Promise.all(Array.from({ length: press }, () => w.startNewKeepingOld(5000)));
  return { w, log: log.filter((l) => l !== "x").join(" ") };
};

let r = await run({ reply: { status: "kept" } });
need(r.log === "keep_session_aside down start toast:success", "kept first, then put down, then started: " + r.log);
need(r.w.sent.end_ms === 5000 && r.w.sent.session_data.sessionNotesList.join() === "one,half a line", "the end and the half-typed line go with it");
need(r.w.selectedProject.value === "", "the next session is not booked to the old project");
need(!r.w.showInactivityModal.value && !r.w.showSessionEndedModal.value, "the question closes");

r = await run({ reply: new Error("offline") });
need(r.log === "keep_session_aside toast:danger" && r.w.isTracking.value && r.w.selectedProject.value === "OLD", "a refused keep leaves the session alone: " + r.log);
r = await run({ reply: { status: "kept", active: { startTime: 2000 } } });
need(r.log === "keep_session_aside down adopt toast:info", "a session another device started is shown, not replaced: " + r.log);
r = await run({ reply: { status: "kept" }, press: 2 });
need(r.log.split("start").length === 2, "a double press starts one session: " + r.log);

// Discard: asked once, and the row is gone before the card moves focus
r = await run({ reply: { status: "kept" } });
r.w.keptSessions.value = [{ startTime: 7 }];
globalThis.fetch = async () => { await new Promise((ok) => setTimeout(ok, 5)); return { ok: true, json: async () => ({ message: [] }) }; };
r.w.postJSON = null;
await r.w.discardKeptSession({ startTime: 7 });
need(r.w.keptSessions.value.length === 1 && r.w.keptDiscardAsked.value === 7, "one press only asks");
await r.w.discardKeptSession({ startTime: 7 });
need(r.w.keptSessions.value.length === 0, "the list is read again before discard returns");
console.warn = warn;

const at = (d, h, m) => new Date(2027, 0, d, h, m).getTime();
const f = keptEntryForm({ startTime: at(1, 10, 0), endedAt: at(1, 12, 30), trackerNotes: "T", sessionNotesList: ["a"], selectedProject: "P", sessionTasks: [{ task: "X" }] });
need(f.mode === "free" && f.session_date === "2027-01-01" && f.from_time === "10:00" && f.to_time === "12:30" && f.project === "P" && f.log.join() === "T,a" && f.block_title === "" && f.session_tasks.length === 1 && f.kept_start === at(1, 10, 0), "the entry box opens filled in");
need(keptEntryForm({ startTime: at(1, 10, 0), endedAt: at(2, 12, 0) }).to_time === "", "a run of over a day has its end asked");
need(keptEntryForm({ startTime: at(1, 10, 0), trackerBlockName: "B" }).mode === "add", "a block's session is logged on its block");

const card = read("src/views/dashboard/DashboardKeptSessions.vue");
need(card.includes("this.$refs.title || document.querySelector('[data-day-title]')") && /<h2 tabindex="-1" data-day-title/.test(read("src/views/dashboard/DashboardDateSelector.vue")), "focus lands on a heading after the last one is discarded");

const modals = read("src/composables/useWorkstationSessionModals.js");
need(modals.split("kept_start: f.kept_start || null").length === 3, "both ways of saving an entry use up the kept session");
for (const [p, fn, save] of [["omnitrack/api/stopwatch.py", "def quick_timer_punch(", "block.insert()"], ["omnitrack/api/timesheet.py", "def log_work_session(", "doc.save()"]]) {
  const s = read(p), body = s.slice(s.indexOf(fn)), claim = body.indexOf("claim_kept_session(user, kept_start)") + 1 || body.indexOf("claim_kept_session(frappe.session.user, kept_start)") + 1;
  need(claim > 0 && claim < body.indexOf(save), `${fn} takes the kept session before it saves`);
}

if (problems.length) { console.error("Kept sessions:\n  " + problems.join("\n  ")); process.exit(1); }
console.log("OK: starting the next session keeps the last one, and a kept session is logged once");
