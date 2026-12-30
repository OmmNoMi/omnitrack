#!/usr/bin/env node
// A Meet row says in one line what happened to your own time, and Join and Leave reach the server.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { attendanceLine, leftLine } from "../src/utils/meetAttendance.js";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const problems = [];
const want = (what, meet, line) => { const got = attendanceLine(meet, (t) => t); if (got !== line) problems.push(`${what}: got "${got}", want "${line}"`); };

want("before the Meet", {}, "");
want("in the Meet", { attendance: "Joined", joined_at: "10:00" }, "Recording your time since 10:00");
want("the stopwatch keeps the time", { attendance: "Joined", joined_at: "10:00", waiting_for_timer: true }, "Your stopwatch is keeping this time.");
want("recorded", { attendance: "Recorded", recorded_hours: 0.5, has_ended: true }, "30 min recorded");
want("already recorded elsewhere", { attendance: "Covered", has_ended: true }, "This time was already recorded.");
want("nobody joined", { has_ended: true }, "You did not join, so nothing was recorded.");

for (const [attendance, line] of [["Recorded", "Left. Your time is saved."], ["Covered", "Left. This time was already recorded."], ["", "Left. Less than a minute is not recorded."]]) {
  if (leftLine({ attendance }) !== line) problems.push(`Leave with attendance "${attendance}" says "${line}"`);
}
if (leftLine({ attendance: "Left", waiting_for_timer: true }) !== "Left. Your stopwatch is keeping this time.") problems.push("Leave says when a stopwatch keeps the time");

const src = fs.readFileSync(path.join(root, "src/composables/useWorkstationMeet.js"), "utf8");
if (!src.includes('meetAction("meet_attendance.join_meet"')) problems.push("useWorkstationMeet.js: Join starts the recording (meet_attendance.join_meet)");
if (!src.includes('meetAction("meet_attendance.leave_meet"')) problems.push("useWorkstationMeet.js: Leave saves the time (meet_attendance.leave_meet)");

const api = fs.readFileSync(path.join(root, "omnitrack/api/meet_attendance.py"), "utf8").replace(/\r\n/g, "\n");
for (const fn of ["join_meet", "leave_meet"]) {
  if (!api.includes(`@retry_on_clash\ndef ${fn}(`)) problems.push(`meet_attendance.py: ${fn} from two tabs at once is tried again, not a server error`);
}
const meetApi = fs.readFileSync(path.join(root, "omnitrack/api/meet.py"), "utf8").replace(/\r\n/g, "\n");
if (!meetApi.includes("@retry_on_clash\ndef update_meet(")) problems.push("meet.py: changing a Meet while someone replies is tried again, not a server error");
const meetForm = fs.readFileSync(path.join(root, "src/components/dialogs/MeetForm.vue"), "utf8");
if (!["work_date: m.own_date", "start_time: m.own_start_time", "end_time: m.own_end_time"].every((f) => meetForm.includes(f))) problems.push("MeetForm.vue: a Meet is edited on its own clock, the one of its time zone");
const rowActions = fs.readFileSync(path.join(root, "src/components/dialogs/MeetRowActions.vue"), "utf8");
if (!rowActions.includes("canChange = computed(() => props.meet.is_organizer && !props.meet.has_started")) problems.push("MeetRowActions.vue: only its organiser can change a Meet, and only before it starts");
const sheets = fs.readFileSync(path.join(root, "omnitrack/api/timesheet.py"), "utf8");
if (!/worked = b_doc\.sessions or flt\(b_doc\.actual_hours\) > 0\s+if worked and sync_mode/.test(sheets)) problems.push("timesheet.py: approving a plan nobody worked makes no Timesheet");

if (!src.includes('"Not saved.", leftLine)')) problems.push("useWorkstationMeet.js: Leave says what happened to the time (leftLine)");

if (problems.length) {
  console.error("Meet attendance:\n" + problems.map((p) => `  - ${p}`).join("\n"));
  process.exit(1);
}
console.log("Meet attendance: each row says what happened to your time.");
