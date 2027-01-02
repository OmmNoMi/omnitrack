#!/usr/bin/env node
// The actions an assistant takes (agent_actions.py, reached through flow_tools.py) keep the page's rules. An assistant drives the same Work Sessions and
// Planned Work Blocks a person does, so it is held to what the page holds them to:
//   - the log window and the payroll lock (permissions.check_timesheet_date_permission), told to
//     the assistant up front in get_my_workspace's log_rules;
//   - nothing is assumed: no invented length, start time, next work or cancel reason;
//   - a session is saved as the page saves it (composeWrapNote: title, log lines, last line),
//     on the day it started, and never thrown away by starting another over it;
//   - a block is cancelled only for one of its DocType's reasons, never in the past and never
//     while a session records on it (planner._check_cancellable, shared with the page);
//   - deleting, discarding and cancelling are asked of the person first;
//   - every refusal says why and changes nothing.
// Each rule below was broken once; the comment by each names how.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { composeWrapNote } from "../src/utils/wrapNote.js";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (rel) => fs.readFileSync(path.join(root, rel), "utf8");
const problems = [];
const AA = "omnitrack/agent_actions.py";
const actions = read(AA);
const FT = "omnitrack/flow_tools.py";
const flow = read(FT);
// A top-level Python function or class, up to the next one
const pyBlock = (src, head) => {
  const i = src.indexOf(head);
  if (i < 0) return "";
  const rest = src.slice(i + head.length);
  const m = rest.match(/\n(?:@frappe\.whitelist\(\)\n)?(?:def |class )/);
  return head + (m ? rest.slice(0, m.index) : rest);
};
const need = (where, body, re, what) => { if (!re.test(body)) problems.push(`${where}: ${what}`); };
const forbid = (where, body, re, what) => { if (re.test(body)) problems.push(`${where}: ${what}`); };

// 1. The page and the server compose a session's notes alike (Python: test_session_lines)
for (const c of JSON.parse(read("omnitrack/tests/fixtures/wrap_notes.json"))) {
  const got = composeWrapNote(c.title, c.lines, c.last);
  if (got !== c.want) problems.push(`src/utils/wrapNote.js: composeWrapNote(${JSON.stringify(c.title)}, ...) gave ${JSON.stringify(got)}, wants ${JSON.stringify(c.want)} as compose_wrap_note does`);
}

// 2. The log window and the payroll lock, told up front
const rules = pyBlock(actions, "def get_log_rules(");
need(AA, actions, /"log_rules": get_log_rules\(\)/, "get_my_workspace returns log_rules");
for (const key of ["log_days_back", "payroll_closed_through", "can_log_from", "min_session_words", "min_log_line_chars"]) {
  need(AA, rules, new RegExp(`"${key}":`), `log_rules tells the assistant ${key}`);
}
const log = pyBlock(actions, "def log_work_session(");
need(AA, log, /check_timesheet_date_permission\(target_date, frappe\.session\.user\)/, "log_work_session checks the day for whoever is asking");

// 3. Nothing is assumed
// A half hour was once logged, and paid, on nobody's word
forbid(AA, log, /\b0\.5\b/, "log_work_session invents no length");
need(AA, log, /if dur_hours <= 0:\n\t\tfrappe\.throw\(_\("Not logged\. Say how long/, "log_work_session refuses a missing length");
// Blocks were made at 09:00 (logging) and 10:00 for an hour (a booked task)
for (const [fn, body] of [["log_work_session", log], ["quick_create_task", pyBlock(actions, "def quick_create_task(")]]) {
  forbid(AA, body, /["'](09|10):00/, `${fn}: no block is put at 09:00 or 10:00 by default`);
}
need(AA, log, /if not from_time:\n\t\t\t\tfrappe\.throw\(_\("Not logged\. Say when it started/, "a new block for logged time needs its start");
// With no task or project, the time once went on the day's first block, whatever it was
need(AA, log, /if match_existing_block and \(task or project\):/, "logged time joins a block only by its task or project");
need(AA, log, /"status": \["not in", \("Cancelled", "Rescheduled"\)\]/, "logged time never joins a cancelled or rescheduled block");
const qct = pyBlock(actions, "def quick_create_task(");
need(AA, qct, /if not block_start:\n\t\t\tfrappe\.throw/, "booking a task's block needs its start");
need(AA, qct, /if not block_end and flt\(expected_time\) <= 0:\n\t\t\tfrappe\.throw/, "booking a task's block needs its end or length");
const sw = pyBlock(actions, "def switch_timer(");
need(AA, sw, /if not \(target_block or target_task\):\n\t\tfrappe\.throw/, "switch needs what comes next");

// The timer once started today on tomorrow's block; the page's Start session shows only on today's (canStart)
const own = pyBlock(actions, "def _check_session_block(");
need(AA, own, /if block\.employee != user:\n\t\tfrappe\.throw/, "a session runs on the person's own block");
need(AA, own, /if getdate\(block\.work_date\) != getdate\(day\):\n\t\tfrappe\.throw/, "a session runs on a block planned for its day");
need(AA, sw, /_check_session_block\(target_block, nowdate\(\)[\s\S]*return switch_active_session\(/, "switch checks the block's day before it saves the running session");
// extend once dropped block_name, and answered "no_active_block" to a person who had approved it
const ext = pyBlock(actions, "def extend_active_block(");
need(AA, ext, /if not block_name:\n\t\tfrappe\.throw/, "extend with no block is refused, not quietly skipped");
need(AA, ext, /update_work_block\(block_name=block_name, end_time=new_end/, "a block nobody is timing is extended by update_work_block's rules");
need(AA, pyBlock(actions, "def omnitrack_schedule("), /extend_active_block\([^)]*block_name=block_name\)/, "omnitrack_schedule passes extend its block");

// 4. A session is saved as the page saves it
const qta = pyBlock(actions, "def quick_timer_action(");
const branch = (name) => (qta.match(new RegExp(`elif action ${name}:[\\s\\S]*?(?=\\n\\telif |\\n\\telse:)`)) || [""])[0];
// Starting over a running session once threw it away, unsaved
need(AA, branch('== "start"'), /if is_parked\(running\):\n\t\t\tfrappe\.throw\([\s\S]*?if is_open\(running\):\n[\s\S]*?frappe\.throw\(_\("Not started\. A session is already running/, "start refuses while a session runs");
need(AA, branch('== "start"'), /if block_name:\n[\s\S]*?convert_utc_to_system_timezone\([\s\S]*?_check_session_block\(block_name, started\.date\(\)[\s\S]*sync_active_session\(session_data/, "start checks the block's day, by the site's clock, before it starts");
need(AA, branch('== "start"'), /"trackerNotes": title,/, "start keeps the title apart from the log lines (it was saved twice)");
need(AA, branch('== "start"'), /frappe\.throw\(_\("Not started\. \{0\} is not a time/, "an unreadable start_time is refused, not read as now");
const stop = branch('== "stop"');
// Only the notes sent with stop were once saved; the session's own log was lost
need(AA, stop, /compose_wrap_note\(active\.get\("trackerNotes"\), active\.get\("sessionNotesList"\), notes\)/, "stop saves the title, the log lines and the last line");
need(AA, stop, /session_date=start_dt\.strftime\("%Y-%m-%d"\)/, "stop saves on the day the session started");
need(AA, stop, /match_existing_block=False/, "stop never moves the time onto another block");
need(AA, sw, /compose_wrap_note\(active\.get\("trackerNotes"\), active\.get\("sessionNotesList"\), current_session_notes\)/, "switch saves the title, the log lines and the last line");
const add = branch('in \\("add_line", "add_note"\\)');
need(AA, add, /get_min_log_line_chars\(\)/, "a log line is held to Minimum Characters per Log Line");
need(AA, add, /active\["linesRev"\] = /, "a new log line is stamped newest (keep_newer_lines)");
forbid(AA, add, /active\["trackerNotes"\] =/, "a log line never replaces the title");
need(AA, branch('== "discard"'), /frappe\.throw\(_\("Nothing to discard/, "discard with nothing running says so");
// adjust once moved every session it touched to today
const adj = pyBlock(actions, "def adjust_work_session(");
need(AA, adj, /session_date=session_date or None,/, "adjust keeps the session's day unless told to move it");
forbid(AA, adj, /nowdate\(\)/, "adjust never assumes today");

// 5. Cancelling a block
const PWB = JSON.parse(read("omnitrack/omnitrack/doctype/planned_work_block/planned_work_block.json"));
const options = PWB.fields.find((f) => f.fieldname === "cancel_reason").options.split("\n").filter(Boolean);
need(AA, actions, /def _cancel_reasons_from_doctype\(\):[\s\S]*?planned_work_block\.json/, "the cancel reasons are read from the DocType");
need(FT, flow, /"cancel_reason": \{"type": "string", "enum": agent_actions\.CANCEL_REASONS,/, "cancel_reason is the DocType's options in the schedule tool");
need(AA, pyBlock(actions, "def update_work_block("), /cancel_note=cancel_note\n/, "update_work_block passes the note on");
const sched = pyBlock(actions, "def omnitrack_schedule(");
need(AA, sched, /elif act == "cancel":\n\t\treturn cancel_work_block\(\n\t\t\tblock_name=block_name,\n\t\t\tcancel_reason=cancel_reason,\n\t\t\tcancel_note=cancel_note,/, "omnitrack_schedule cancels with the person's reason and note");
need(AA, pyBlock(actions, "def cancel_work_block("), /cancel_reason/, "cancel_work_block takes a reason");
const PL = "omnitrack/api/planner.py";
const planner = read(PL);
const check = pyBlock(planner, "def _check_cancellable(");
need(PL, check, /if block_date < today:\n\t\tfrappe\.throw/, "a past block is not cancelled");
need(PL, check, /if cancel_reason not in reasons:\n\t\tfrappe\.throw/, "only the DocType's reasons are taken");
need(PL, check, /is_open\(active\) and active\.get\("trackerBlockName"\) == doc\.name:\n\t\tfrappe\.throw/, "a block a session records on is not cancelled");
need(PL, pyBlock(planner, "def update_work_block("), /if status == "Cancelled":\n\t\t_check_cancellable\(doc, cancel_reason\)/, "update_work_block checks every cancel");
if (JSON.stringify(options) !== JSON.stringify(["Client No-Show", "Client Requested Reschedule", "Dependency Blocked", "Internal Priority Shift", "Meeting Cancelled", "Other"])) {
  problems.push("planned_work_block.json: cancel_reason's options changed; check workBlockStore's cancelReasons and this list");
}

// 6. Asked first (that Flow also stops for the person's yes: check_flow_tools.mjs)
const says = (name) => (flow.match(new RegExp(`\\n${name} = \\(\\n[\\s\\S]*?\\n\\)`)) || [""])[0];
need(FT, says("SESSION_DESCRIPTION"), /'discard' \([^)]*ask the person first\)[\s\S]*'delete' \([^)]*ask the person first/, "the session tool asks first before discard and delete");
need(FT, says("SCHEDULE_DESCRIPTION"), /'cancel' \([^)]*ask them first, naming the block, and never pick the reason/, "the schedule tool asks first before a cancel");

// 7. No old rule is told to the assistant
const stale = /3 char|today and yesterday|today\/yesterday|configured horizon|8h target|8\.0-hour target|logged timesheets/i;
const GUIDE = "docs/OMNITRACK_FLOW_INTEGRATION.md";
for (const [file, text] of [[AA, actions], [FT, flow], [GUIDE, read(GUIDE)]]) {
  forbid(file, text, stale, "no outdated rule in what the assistant or its reader is told (3 characters, today and yesterday, the horizon)");
}

if (problems.length) {
  console.error("FAIL: agent actions:\n  " + problems.join("\n  "));
  process.exit(1);
}
console.log("OK: the agent actions keep the log window, assume nothing, save sessions as the page does, cancel only for a real reason and ask first");
