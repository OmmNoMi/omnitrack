#!/usr/bin/env node
// Time shared between projects adds up to what was worked, on the page as on the server.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { entryMinutes, evenShares, firstShare, shareTimes } from "../src/utils/splitMinutes.js";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (p) => fs.readFileSync(path.join(root, p), "utf8");
const problems = [];
const need = (ok, what) => { if (!ok) problems.push(what); };
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

for (let total = 6; total < 700; total++) for (let n = 2; n <= 6; n++) {
  const s = evenShares(total, n);
  if (s.reduce((a, b) => a + b, 0) !== total || s.some((m) => m < 1) || entryMinutes(Math.round((total / 60) * 100) / 100) !== total) { need(false, `even shares of ${total} by ${n}`); break; }
}
need(firstShare(120, [45, 15]) === 60, "what the others take comes off the first");
need(same(shareTimes("10:00:00", "12:00:00", [60, 60]), [[600, 660], [660, 720]]), "shares run end to end");
need(same(shareTimes("23:00:00", "02:00:00", [120, 60]), [[1380, 60], [60, 120]]), "past midnight");

const api = read("omnitrack/api/session_split.py");
const fn = api.slice(api.indexOf("def split_work_session("), api.indexOf("\ndef _shorten("));
need(/@frappe\.whitelist\(methods=\["POST"\]\)\ndef split_work_session/.test(api), "split_work_session is POST only");
for (const [re, why] of [
  [/for_update=True/, "locks the block, so a double press splits once"],
  [/_require_time_owner\(doc\)/, "only the owner or a time editor splits"],
  [/check_timesheet_date_permission\(day/, "a closed day stays closed"],
  [/_refuse_if_settled\(doc\)/, "approved or billed time is not split"],
  [/_shorten\([\s\S]*sync_work_block_timesheet[\s\S]*_book\(/, "the entry is shortened before the new parts are booked"],
]) need(re.test(fn), "session_split.py: " + why);
need(!/active_session|Employee Checkin/.test(api), "session_split.py: leaves the running timer and attendance alone");

const dlg = read("src/components/dialogs/SplitSessionDialog.vue");
need(/role="alert"/.test(dlg), "SplitSessionDialog.vue: a refusal shows in the dialog");
need(/canSplit\(\) \{[^}]*canEdit[^}]*!== 'Approved'/.test(read("src/drawers/SessionDetailDrawer.vue")), "SessionDetailDrawer.vue: Split is for an entry the person may edit, not yet approved");

if (problems.length) { console.error("FAIL: splitting time:\n  " + problems.join("\n  ")); process.exit(1); }
console.log("OK: time split between projects adds up to the time worked");
