#!/usr/bin/env node
// A session left running ends at its last activity and waits for the person. The page follows the
// server, never restarts that clock by itself, and never saves or drops the session for them.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { ref } from "vue";
import { useSessionParking, settleParked, isOpen } from "../src/composables/useSessionParking.js";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (p) => fs.readFileSync(path.join(root, p), "utf8");
const problems = [];
const need = (ok, what) => { if (!ok) problems.push(what); };

const MIN = 60000, t0 = Date.now() - 300 * MIN, end = t0 + 10 * MIN;
const isTracking = ref(true), startTime = ref(t0), trackerSeconds = ref(0);
const p = useSessionParking({ isTracking, startTime, trackerSeconds });

p.adopt({ status: "parked", endedAt: end }, true);
need(p.parkedAt.value === end && trackerSeconds.value === 600, "adopting a parked copy ends the clock at the last activity");
p.adopt({ status: "active" }, true);
need(p.parkedAt.value === end, "an older running copy does not restart the clock");
need(p.fields().status === "parked" && p.fields().endedAt === end, "a sync sends it as parked");
p.resume();
need(p.parkedAt.value === 0 && trackerSeconds.value >= 299 * 60, "Still working counts all the time since the start");
need(p.fields().status === "active" && p.fields().resumedFrom === end, "the answer goes to the server");
p.adopt({ status: "parked", endedAt: end }, true);
need(p.parkedAt.value === 0, "a copy parked before the answer does not stop the clock again");
p.adopt({ status: "parked", endedAt: end + 200 * MIN }, true);
need(p.parkedAt.value === end + 200 * MIN, "left running again later, it is asked again");
p.adopt({ status: "active" }, false);
need(p.parkedAt.value === 0 && p.resumedFrom.value === 0, "another session starts with a clean clock");
p.adopt({ status: "parked", endedAt: end }, true);
isTracking.value = false;
need(p.parkedAt.value === 0, "stopping clears it");
need(settleParked({}, { status: "parked", endedAt: end }).endedAt === end && isOpen("parked") && !isOpen("stopped"), "a parked session is still an open one");

// The 30-minute question, run from the page's own code: a fresh page has its own opening time, and
// that is not activity, or every reload hides the time away
const clock = read("src/composables/useWorkstationSessionClock.js");
const noteMs = (clock.match(/const lastNoteMs = \(\) => \{[\s\S]*?\n  \};/) || [])[0];
const check = (clock.match(/const checkInactivity = \(\) => \{[\s\S]*?\n  \};/) || [])[0];
need(noteMs && check, "useWorkstationSessionClock.js: lastNoteMs and checkInactivity are where this check reads them");
need(clock.indexOf("const loadedAt = getLastLocalUpdate();") > clock.indexOf("} = sessionSyncStore;"), "useWorkstationSessionClock.js: the opening time is read once the session store exists");
let rings = 0;
const asks = (quietMin, editedMinAgo, askedMinAgo, checkInWaiting = false) => {
  rings = 0;
  const ring = () => { rings++; };
  const now = Date.now(), loadedAt = now - 1000, shown = ref(false), nothing = () => {};
  const edited = editedMinAgo == null ? loadedAt : now - editedMinAgo * MIN;
  new Function("isTracking", "showInactivityModal", "parkedAt", "lastActivityTime", "lastInactivityAlertTime", "idleSinceMs", "getLastLocalUpdate",
    "loadedAt", "playInactivityChime", "showToast", "hoursMinutes", "dispatchInactivityNotification", "trackerNotes", "checkInWaiting", `${noteMs}\n${check}\ncheckInactivity();`)(
    ref(true), shown, ref(0), ref(now - quietMin * MIN), ref(askedMinAgo == null ? 0 : now - askedMinAgo * MIN), ref(0), () => edited, loadedAt, ring, nothing, String, ring, ref(""), () => checkInWaiting);
  return shown.value;
};
if (noteMs && check) {
  need(asks(40) && rings === 2, "a page just opened asks about 40 quiet minutes");
  need(asks(40, null, null, true) && rings === 0, "with the 25-minute question still waiting, the page asks without a second sound or alert");
  need(!asks(20), "20 quiet minutes are not asked about");
  need(!asks(40, 5), "a change made here 5 minutes ago is activity");
  need(!asks(40, null, 10), "a question already waiting is not asked again");
  need(asks(40, null, -330), "a question stamped in the future was never asked");
  need(!asks(130), "past two hours the ended-session question asks instead");
}

// Only the three answers leave the dialog, and nothing here saves by itself
const modal = read("src/components/dialogs/SessionEndedModal.vue");
need(/emits: \[[^\]]*"still-working"[^\]]*\]/.test(modal) && /data-ended-log/.test(modal) && /data-ended-adjust/.test(modal), "SessionEndedModal.vue: log, change the end, or still working");
need(!/postJSON|fetch\(/.test(modal), "SessionEndedModal.vue: saves nothing itself");

// An entry added by hand is about the past: the running session goes on
const modals = read("src/composables/useWorkstationSessionModals.js");
need((modals.match(/keep_active_session: 1/g) || []).length === 2, "useWorkstationSessionModals.js: both ways of adding an entry by hand keep the running session");
for (const f of ["omnitrack/api/stopwatch.py", "omnitrack/api/timesheet.py"]) {
  need(/if not cint\(keep_active_session\):\s*sync_active_session\(None\)/.test(read(f)), `${f}: an entry added by hand never stops the running session`);
}
need(!/logged_via="(?!Manual"|Stopwatch"|Import"|AI Assistant")[^"]*"/.test(read("omnitrack/api/stopwatch.py")), "stopwatch.py: every source is one the Work Session form has, or the entry is refused");

if (problems.length) { console.error("FAIL: a session left running:\n  " + problems.join("\n  ")); process.exit(1); }
console.log("OK: a session left running ends at its last activity and waits for the person's answer");
