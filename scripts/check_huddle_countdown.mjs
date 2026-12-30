#!/usr/bin/env node
// A huddle ends at one moment for everybody. Its countdown was read from ends_at, which is the
// site's wall-clock time, so a browser in another timezone showed hours left, or "Time up" at once.
// The countdown runs from ends_at_ms, the same moment in every timezone.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const file = "src/composables/useWorkstationVirtualRoom.js";
const src = fs.readFileSync(path.join(root, file), "utf8").replace(/\r\n/g, "\n");
const problems = [];

const body = src.match(/const computeRemaining = (\(huddle\) => \{\n[\s\S]*?\n  \});/);
if (!body) {
  problems.push(`${file}: computeRemaining not found; update this check with it`);
} else {
  const computeRemaining = new Function(`return ${body[1]}`)();
  const huddle = { ends_at: "2001-01-01 00:00:00", ends_at_ms: Date.now() + 600_000 };
  const left = computeRemaining(huddle);
  if (left < 598 || left > 600) problems.push(`${file} computeRemaining: ten minutes left reads as ${left}s; count to ends_at_ms`);
  if (computeRemaining({ ends_at_ms: Date.now() - 5000 }) !== 0) problems.push(`${file} computeRemaining: a huddle that is over must read 0`);
  if (computeRemaining(null) !== 0) problems.push(`${file} computeRemaining: no huddle must read 0`);
}
if (/\bends_at\b/.test(src.replace(/\/\/.*$/gm, ""))) problems.push(`${file}: ends_at is site time; use ends_at_ms`);

// Live events can be missed, so the poll must move a huddle on by itself.
const { useWorkstationVirtualRoom } = await import(pathToFileURL(path.join(root, file)).href);
let refreshes = 0;
const running = { huddle_id: "h1", ends_at_ms: Date.now() + 600_000 };
const w = {
  postJSON: async (method) => (method.endsWith("extend_huddle") ? { ...running, ends_at_ms: running.ends_at_ms + 600_000 } : {}),
  fetchWorkstationData: async () => { refreshes += 1; },
};
globalThis.document = { title: "", visibilityState: "hidden" };
const warn = console.warn;
console.warn = () => {}; // onUnmounted has no component here
useWorkstationVirtualRoom(w);
console.warn = warn;
w.pendingSentHuddle.value = running;
w.applyVirtualRoomPayload({ active_huddle: running });
if (w.pendingSentHuddle.value) problems.push(`${file}: an accepted invite must stop "Waiting for … to accept"`);
await w.extendHuddle(10);
if (refreshes !== 1) problems.push(`${file}: extending moves the block, so the dashboard must refresh`);
w.applyVirtualRoomPayload({ active_huddle: null });
w.applyVirtualRoomPayload({ active_huddle: null });
if (refreshes !== 2) problems.push(`${file}: a huddle that ended must refresh the dashboard once, not ${refreshes - 1} times`);

// A refusal is said in the dialog while it is open, and as a toast from the floating countdown.
let toasts = [];
const r = {
  postJSON: async () => { throw new Error("Pick someone else."); },
  showToast: (m) => { toasts.push(m); },
  fetchWorkstationData: async () => {},
};
console.warn = () => {};
useWorkstationVirtualRoom(r);
console.warn = warn;
r.showVirtualRoomModal.value = true;
if (await r.sendHuddleInvite(["a@example.com"], 15)) problems.push(`${file}: a refused invite must not look sent`);
if (r.virtualRoomError.value !== "Not sent. Pick someone else." || toasts.length) problems.push(`${file}: with the dialog open a refusal is said in it, not in a toast`);
r.showVirtualRoomModal.value = false;
r.applyVirtualRoomPayload({ active_huddle: running });
await r.extendHuddle(10);
if (toasts.length !== 1 || r.virtualRoomError.value) problems.push(`${file}: with the dialog closed a refusal is a toast`);

// Every poll applies a payload. Restarting the timers each time put the next heartbeat off for
// ever, so people dropped out of the room while still in it.
const realInterval = globalThis.setInterval;
const started = [];
globalThis.setInterval = (fn, ms) => { started.push(ms); return started.length; };
let said = [];
const p = { postJSON: async () => ({ huddle_id: "h2", status: "pending" }), showToast: (m) => { said.push(m); }, fetchWorkstationData: async () => {} };
console.warn = () => {};
useWorkstationVirtualRoom(p);
console.warn = warn;
document.title = "Workstation";
for (let i = 0; i < 3; i++) p.applyVirtualRoomPayload({ is_in_room: true, active_huddle: running });
if (started.filter((ms) => ms === 60000).length !== 1) problems.push(`${file}: a poll must not restart the heartbeat`);
if (started.filter((ms) => ms === 1000).length !== 1) problems.push(`${file}: a poll must not restart the countdown`);
if (document.title === "Workstation") problems.push(`${file}: a running huddle shows in the tab title`);
p.applyVirtualRoomPayload({ active_huddle: null });
if (document.title !== "Workstation") problems.push(`${file}: the tab gets its own title back after a huddle`);
globalThis.setInterval = realInterval;

// The person who invited hears what became of it, without live events
p.pendingSentHuddle.value = { huddle_id: "h2", declined_names: [] };
p.applyVirtualRoomPayload({ sent_invite: { huddle_id: "h2", status: "declined", declined_names: ["Asha"] } });
if (said.pop() !== "Asha declined the huddle" || p.pendingSentHuddle.value) problems.push(`${file}: a declined invite must be said`);
p.pendingSentHuddle.value = { huddle_id: "h2" };
p.applyVirtualRoomPayload({ sent_invite: null });
if (said.pop() !== "Nobody answered, so the invite has ended" || p.pendingSentHuddle.value) problems.push(`${file}: an invite that ran out must be said`);

if (problems.length) {
  console.error("Huddle countdown:\n" + problems.map((p) => `  - ${p}`).join("\n"));
  process.exit(1);
}
console.log("Huddle countdown: counts to the same moment in every timezone, and the poll keeps up.");
process.exit(0); // the composable's timers would keep the process alive
