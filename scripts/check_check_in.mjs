#!/usr/bin/env node
// Every 25 minutes without a line, a running session asks what the person is working on, in a small
// window that comes, takes one line and goes. Runs the page's own code against a pretend browser.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { ref, nextTick } from "vue";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (p) => fs.readFileSync(path.join(root, p), "utf8");
const problems = [];
const need = (ok, what) => { if (!ok) problems.push(what); };
const MIN = 60000;

const store = new Map();
globalThis.localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)) };
const el = () => ({ style: {}, classList: { toggle() {} }, setAttribute() {}, appendChild() {} });
globalThis.document = { hidden: true, hasFocus: () => false, styleSheets: [], documentElement: { lang: "en" } };
const windows = [];
let inClick = false, allowed = [];
const openWindow = async () => {
  allowed.push(inClick);
  if (!inClick) throw new Error("NotAllowedError");
  const on = {};
  const win = { closed: false, document: { documentElement: el(), head: el(), body: el(), createElement: el }, addEventListener: (n, f) => { on[n] = f; },
    close() { if (win.closed) return; win.closed = true; if (on.pagehide) on.pagehide(); } };
  windows.push(win);
  return win;
};
globalThis.window = { documentPictureInPicture: { requestWindow: openWindow }, focus: () => { window.focused = true; } };
const alerts = [];
globalThis.Notification = class { constructor(title) { this.title = title; alerts.push(this); } close() { this.closed = true; } };
Notification.permission = "granted";
const click = (f) => { inClick = true; const r = f(); inClick = false; return r; };

const { useWorkstationCheckIn } = await import("../src/composables/useWorkstationCheckIn.js");
const page = ({ startedAgo = 60, lineAgo = null, nature = "Work", keep = false } = {}) => {
  if (!keep) { store.clear(); alerts.length = 0; windows.length = 0; allowed = []; }
  const w = {
    isTracking: ref(true), isDarkMode: ref(false), parkedAt: ref(0), startTime: ref(Math.round(Date.now() / MIN) * MIN - startedAgo * MIN), trackerSeconds: ref(0),
    trackerNature: ref(nature), isSessionElevated: ref(false), showInactivityModal: ref(false), lines: [], rings: 0, active: 0,
    isNonWorkingNature: (n) => n === "Break", edited: lineAgo == null ? 0 : Date.now() - lineAgo * MIN, linesEditedAt: () => w.edited,
    appendSessionLine: (t) => { w.lines.push(t); w.edited = Date.now(); }, recordUserActivity: () => { w.active++; },
    playInactivityChime: () => { w.rings++; }, showToast() {}, dispatchInactivityNotification() {},
  };
  useWorkstationCheckIn(w);
  return w;
};
const open = (w) => { w.checkIn(); return w.checkInOpen.value; };

need(open(page({ startedAgo: 26 })), "a session 26 minutes old with no line is asked about");
need(!open(page({ startedAgo: 24 })), "24 minutes is too soon");
need(!open(page({ lineAgo: 10 })), "a line written 10 minutes ago puts the question off");
need(open(page({ lineAgo: 26 })), "26 minutes after the last line it asks");
need(!open(page({ nature: "Break" })), "never during a break");

let w = page(); w.checkIn(); w.checkIn();
need(w.rings === 1 && alerts.length === 1, "one question rings and alerts once");
need(windows.length === 0 && allowed.length === 0, "no window is asked for without a click");
await click(() => alerts[0].onclick());
need(allowed.join() === "true" && windows.length === 1 && w.checkInBody.value === windows[0].document?.body, "a click on the alert opens the window, asked for inside the click itself");
w.answerCheckIn("Wrote the report");
need(w.lines.join() === "Wrote the report" && w.active > 0, "the answer is a line of the session and counts as being there");
need(windows[0]?.closed && !w.checkInBody.value && !w.checkInOpen.value && alerts[0].closed, "after the answer the window goes away, and the alert with it");
need(!open(w), "after an answer the next question is 25 minutes off");

w = page(); w.checkIn(); await click(() => alerts[0].onclick()); windows[0]?.close();
need(!w.checkInOpen.value && !open(w) && w.lines.length === 0, "closing the window is an answer: nothing written, asked again in 25 minutes");
w = page(); w.checkIn(); w.skipCheckIn();
need(!open(w) && w.lines.length === 0, "Still on it writes nothing and waits for the next 25 minutes");

w = page(); w.checkIn(); await click(() => alerts[0].onclick()); w.isTracking.value = false; await nextTick();
need(windows[0]?.closed && !w.checkInOpen.value, "an ended session takes its window with it");
w = page(); w.checkIn(); await click(() => alerts[0].onclick()); w.parkedAt.value = Date.now(); await nextTick();
need(windows[0]?.closed, "a session ended at its last activity takes its window with it");
w = page(); w.checkIn(); w.checkInDraft.value = "half a li"; w.edited = Date.now(); w.checkIn();
need(!w.checkInOpen.value && w.checkInDraft.value === "half a li", "a line from another device closes the question and keeps the words being typed");

w = page(); w.checkIn(); const second = page({ keep: true }); second.checkIn();
need(second.checkInOpen.value && second.rings === 0 && alerts.length === 1, "two tabs open: the question rings once");
w.skipCheckIn(); second.checkIn();
need(!second.checkInOpen.value, "an answer in one tab closes the other's");

w = page({ startedAgo: 2 }); await click(() => w.checkInNow()); w.checkIn();
need(windows.length === 1 && w.checkInOpen.value, "Write a line opens the window at any time and it stays until answered");
w = page(); w.toggleCheckIns();
need(!open(w) && !open(page({ keep: true })), "turned off, it stays off after a reload");
w = page(); w.showInactivityModal.value = true; w.checkIn();
need(w.rings === 0 && alerts.length === 0, "over the still-working question it does not ring");

// Voice typing
const heard = [];
class Speech { constructor() { heard.push(this); } start() {} stop() { this.onend(); } abort() { this.aborted = true; } static async available() { return Speech.local; } }
window.SpeechRecognition = Speech;
const { useVoiceTyping } = await import("../src/composables/useVoiceTyping.js");
const say = (r, ...t) => r.onresult({ results: t.map((x) => [{ transcript: x }]) });
let text = "Report:";
const v = useVoiceTyping({ getText: () => text, setText: (t) => { text = t; } });
need(heard.length === 0, "the microphone never starts by itself");
Speech.local = "downloadable"; await v.checkOnDevice(); v.startVoice();
need(!heard[0].processLocally && !v.onDevice.value, "a language not on the device is not claimed to be");
say(heard[0], "first part", " second");
need(text === "Report: first part second", "what is heard goes after what was typed");
v.dropVoice(); text = ""; say(heard[0], "late words");
need(text === "" && heard[0].aborted, "nothing heard late reaches the field");
Speech.local = "available"; await v.checkOnDevice(); v.startVoice();
need(heard[1].processLocally === true, "speech stays on the device when the browser can hear it there");
heard[1].onerror({ error: "not-allowed" }); heard[1].onend();
need(/blocked/.test(v.voiceNote.value) && !v.listening.value, "a blocked microphone says so");

const card = read("src/components/layout/CheckInCard.vue");
need(/if \(canSpeak && !onDevice\.value\) return "[^"]*online speech service/.test(card), "CheckInCard.vue: says that voice typing may use an online speech service");
need(/onBeforeUnmount\(dropVoice\)/.test(card), "CheckInCard.vue: the microphone stops when the card goes");
need(!/tooltip=|Popover|Tooltip|<Dropdown|<Select/.test(card), "CheckInCard.vue: no tooltip or popover, which would open on the page behind the window");

if (problems.length) {
  console.error("FAIL: the 25-minute question\n" + problems.map((x) => "  - " + x).join("\n"));
  process.exit(1);
}
console.log("SUCCESS: the 25-minute question comes, takes a line and goes.");
