import frappe
from frappe.utils import flt
from unittest.mock import patch
from frappe.tests.utils import FrappeTestCase

# ommnomi.local has no ERPNext: the Link targets Project / Task / Timesheet do not exist,
# so the test-record dependency scanner must not try to generate them.
IGNORE_TEST_RECORD_DEPENDENCIES = ["Project", "Task", "Timesheet"]


def _block(**kw):
	doc = frappe.new_doc("Planned Work Block")
	doc.update({
		"employee": "Administrator",
		"work_date": "2026-09-10",
		"start_time": "09:00:00",
		"end_time": "11:00:00",
	})
	doc.update(kw)
	doc.flags.ignore_permissions = True
	doc.flags.ignore_links = True
	return doc


def _book_for_logged_time(**kw):
	"""Books a block to hold time a test then logs on it, as agent_actions.log_work_session does: a plan
	is for time still to come, so a block for an hour already past today is booked this way."""
	from omnitrack.api import book_work_block

	frappe.flags.omnitrack_block_for_logged_time = True
	try:
		return book_work_block(**kw)
	finally:
		frappe.flags.omnitrack_block_for_logged_time = False


class TestPlannedWorkBlock(FrappeTestCase):
	def setUp(self):
		# Redis is outside the rollback. Administrator's active session may be someone's real,
		# running one: put it back exactly as it was, or tests that tick tasks write into its notes.
		live = frappe.cache.hget("omnitrack:active_session", "Administrator")
		self.addCleanup(lambda: frappe.cache.hset("omnitrack:active_session", "Administrator", live) if live else frappe.cache.hdel("omnitrack:active_session", "Administrator"))
		frappe.cache.hdel("omnitrack:active_session", "Administrator")
		frappe.db.delete("DefaultValue", {"defkey": "omnitrack_active_session", "parent": "Administrator"})
		# quick_timer_punch ends its stop branch in sync_active_session(), which calls
		# frappe.db.commit(). That commit flushes every row the test just inserted, so
		# tearDown's rollback cannot undo it and the blocks land in real site data.
		# Neutralise the commit itself rather than the sync: the sync still runs (two
		# tests below depend on its real behaviour), but nothing escapes the rollback.
		patcher = patch("frappe.db.commit")
		patcher.start()
		self.addCleanup(patcher.stop)

	"""Invariants for the plan-vs-actual roll-up. These cover future changes to
	`calculate_duration` / `roll_up_sessions` — do not weaken them.
	"""

	def test_duration_from_times(self):
		doc = _block(start_time="09:00:00", end_time="13:30:00").insert()
		self.assertEqual(doc.duration_hours, 4.5)

	def test_duration_splits_over_midnight(self):
		doc = _block(start_time="23:00:00", end_time="02:00:00").insert()
		self.assertEqual(doc.duration_hours, 3.0)

	def test_actual_is_sum_of_sessions_and_variance_is_actual_minus_planned(self):
		doc = _block(start_time="09:00:00", end_time="12:00:00")  # planned 3h
		doc.append("sessions", {"session_date": "2026-09-10", "hours": 1.25})
		doc.append("sessions", {"session_date": "2026-09-10", "hours": 0.75})
		doc.insert()
		self.assertEqual(doc.actual_hours, 2.0)
		self.assertEqual(doc.variance_hours, -1.0)

		doc.append("sessions", {"session_date": "2026-09-10", "hours": 2.0})
		doc.save()
		self.assertEqual(doc.actual_hours, 4.0)
		self.assertEqual(doc.variance_hours, 1.0)  # overran the plan

	def test_session_hours_fit_between_its_times(self):
		"""A stopwatch left running for days once saved 342.5h on a 09:34-16:04 row. Hours never
		exceed what a session's times hold (past midnight once); fewer is a break taken out."""
		doc = _block()
		doc.append("sessions", {"session_date": "2026-09-10", "from_time": "09:34:00", "to_time": "16:04:00", "hours": 342.5})
		self.assertRaises(frappe.ValidationError, doc.insert)

		doc = _block()
		doc.append("sessions", {"session_date": "2026-09-10", "from_time": "09:34:00", "to_time": "16:04:00", "hours": 6.5})
		doc.append("sessions", {"session_date": "2026-09-10", "from_time": "22:00:00", "to_time": "02:00:00", "hours": 4.0})
		doc.append("sessions", {"session_date": "2026-09-10", "from_time": "17:00:00", "to_time": "18:00:00", "hours": 0.5})
		doc.insert()
		self.assertEqual(doc.actual_hours, 11.0)

		# A row already stored that way does not stop the block being saved for something else
		frappe.db.set_value("OmniTrack Work Session", doc.sessions[0].name, "hours", 342.5)
		doc.reload()
		doc.deliverable_notes = "Reviewed"
		doc.save()
		# but changing that row asks for hours that fit
		doc.sessions[0].to_time = "16:05:00"
		self.assertRaises(frappe.ValidationError, doc.save)

	def test_status_tracks_reality_unless_cancelled(self):
		today = frappe.utils.nowdate()
		doc = _block(work_date=today, start_time="09:00:00", end_time="12:00:00").insert()
		self.assertEqual(doc.status, "Planned")

		doc.append("sessions", {"session_date": today, "hours": 1.0})
		doc.save()
		self.assertEqual(doc.status, "In Progress")

		doc.append("sessions", {"session_date": today, "hours": 2.0})
		doc.save()
		self.assertIn(doc.status, ("Completed", "Logged (Full)"))

		doc.status = "Cancelled"
		doc.save()
		self.assertEqual(doc.status, "Cancelled")  # never auto-advanced away from Cancelled

	def test_log_work_session_splits_over_midnight(self):
		from omnitrack.api import log_work_session
		doc = _block(start_time="22:00:00", end_time="03:00:00", work_date="2026-09-10").insert()
		res = log_work_session(
			block_name=doc.name,
			from_time="23:00:00",
			to_time="02:00:00",
			session_date="2026-09-10",
			notes="Overnight deployment"
		)
		self.assertEqual(res["status"], "success")
		self.assertEqual(res["actual_hours"], 3.0)

		reloaded = frappe.get_doc("Planned Work Block", doc.name)
		self.assertEqual(len(reloaded.sessions), 2)
		s1, s2 = reloaded.sessions[0], reloaded.sessions[1]
		self.assertEqual(str(s1.session_date), "2026-09-10")
		self.assertEqual(s1.hours, 1.0)
		self.assertEqual(str(s2.session_date), "2026-09-11")
		self.assertEqual(s2.hours, 2.0)

	def test_quick_timer_punch_flexible_args(self):
		from omnitrack.api import quick_timer_punch
		res = quick_timer_punch(
			duration_hours=1.5,
			notes="Ad-hoc debug punch",
			task_nature="⚠️ Unplanned Ops"
		)
		self.assertEqual(res["status"], "success")
		block_name = res["block"]
		blk = frappe.get_doc("Planned Work Block", block_name)
		self.assertEqual(blk.duration_hours, 1.5)
		# A legacy value is read as its kind; a punch's block is unplanned because no block was planned
		self.assertEqual(blk.task_nature, "Work")
		self.assertEqual(blk.unplanned, 1)
		self.assertIn(blk.status, ("Completed", "Logged (Full)"))

	def test_quick_timer_punch_in(self):
		from omnitrack.api import quick_timer_punch
		res = quick_timer_punch(action="punch_in")
		self.assertEqual(res["status"], "success")
		self.assertTrue(res["message"].startswith("Punched IN at "))

		res_start = quick_timer_punch(action="start")
		self.assertEqual(res_start["status"], "success")
		self.assertTrue(res_start["message"].startswith("Punched IN at "))

	def test_planner_data_away_count(self):
		from omnitrack.api import get_planner_data
		# 2026-09-07 is Monday, 2026-09-13 is Sunday
		_block(work_date="2026-09-08", task_nature="Work", duration_hours=4.0).insert()
		_block(work_date="2026-09-09", task_nature="Away", duration_hours=8.0).insert()
		data = get_planner_data(employee="Administrator", week_start="2026-09-07")
		totals = data["totals"]
		self.assertGreaterEqual(totals["away_count"], 1)
		# Away blocks are excluded from planned_hours
		leave_block = next((b for b in data["blocks"] if b["work_date"] == "2026-09-09"), None)
		self.assertIsNotNone(leave_block)
		self.assertTrue(leave_block["is_away"])

	def test_planner_times_are_zero_padded(self):
		"""Every time string get_planner_data emits must be zero-padded HH:MM:SS.

		Frappe Time fields come back as timedelta, and str(timedelta) drops the
		leading zero on single-digit hours ("7:30:55"), which broke the calendar's
		hhmm() slice. This is an invariant over ALL blocks and sessions in the
		payload, so it also covers fields added later.
		"""
		import re
		doc = _block(work_date="2026-09-08", start_time="07:30:55", end_time="09:05:00")
		doc.append("sessions", {"session_date": "2026-09-08", "from_time": "08:00:00",
					"to_time": "09:00:00", "hours": 1.0})
		doc.insert()
		from omnitrack.api import get_planner_data
		data = get_planner_data(employee="Administrator", week_start="2026-09-07")
		pat = re.compile(r"^\d{2}:\d{2}:\d{2}$")
		checked = 0
		for b in data["blocks"]:
			for key in ("start_time", "end_time"):
				if b.get(key):
					self.assertRegex(b[key], pat, f"block {b['name']}.{key} = {b[key]!r}")
					checked += 1
			for sess in b.get("sessions") or []:
				for key in ("from_time", "to_time"):
					if sess.get(key):
						self.assertRegex(sess[key], pat, f"session.{key} = {sess[key]!r}")
						checked += 1
		self.assertGreater(checked, 0, "no time strings in payload — test is not exercising anything")

	def test_time_str_pads_single_digit_hours(self):
		from datetime import timedelta
		from omnitrack.api import _time_str
		self.assertEqual(_time_str(timedelta(hours=7, minutes=30, seconds=55)), "07:30:55")
		self.assertEqual(_time_str(timedelta(hours=23, minutes=46)), "23:46:00")
		self.assertEqual(_time_str("7:30:55"), "07:30:55")
		self.assertEqual(_time_str(None), "")
		self.assertEqual(_time_str(""), "")

	def test_planner_data_custom_date_range_4days(self):
		from omnitrack.api import get_planner_data
		data = get_planner_data(employee="Administrator", start_date="2026-09-08", end_date="2026-09-11")
		self.assertEqual(len(data["days"]), 4)
		self.assertEqual(data["days"][0], "2026-09-08")
		self.assertEqual(data["days"][3], "2026-09-11")

	def test_assigned_tasks_attention_detection(self):
		from omnitrack.api import get_assigned_tasks
		# Create a past ToDo to test overdue detection
		td = frappe.get_doc({
			"doctype": "ToDo",
			"description": "Critical unbooked test task",
			"allocated_to": "Administrator",
			"date": "2026-08-01",
			"priority": "High",
			"status": "Open",
		}).insert()
		res = get_assigned_tasks(employee="Administrator")
		att = res.get("attention_tasks", [])
		found = next((t for t in att if t.get("ref") == f"todo:{td.name}"), None)
		self.assertIsNotNone(found, "Overdue ToDo must be flagged in attention_tasks")
		self.assertEqual(found.get("attention_level"), "critical")
		self.assertTrue(found.get("is_overdue"))

	def test_break_leave_absent_are_non_working_non_paid(self):
		from omnitrack.api import get_planner_data, create_timesheet_from_work_block
		# Create Break and Away blocks in an isolated week
		b_break = _block(work_date="2027-01-05", start_time="13:00:00", end_time="14:00:00", task_nature="Break").insert()
		b_leave = _block(work_date="2027-01-06", start_time="09:00:00", end_time="17:00:00", task_nature="Away").insert()
		# A legacy value is stored as its kind: Absent is Away
		b_absent = _block(work_date="2027-01-07", start_time="09:00:00", end_time="17:00:00", task_nature="Absent").insert()
		self.assertEqual(b_absent.task_nature, "Away")
		b_work = _block(work_date="2027-01-05", start_time="09:00:00", end_time="13:00:00", task_nature="Work").insert()

		data = get_planner_data(employee="Administrator", week_start="2027-01-04")
		totals = data["totals"]
		# Planned hours must only sum working blocks, NOT break/leave/absent
		self.assertEqual(totals["planned_hours"], 4.0)
		self.assertEqual(totals["non_working_hours"], 17.0)
		self.assertEqual(totals["away_count"], 3)
		self.assertEqual(totals["block_count"], 1)

		# Check block flags
		break_block = next((b for b in data["blocks"] if b["name"] == b_break.name), None)
		self.assertIsNotNone(break_block)
		self.assertTrue(break_block["is_away"])
		self.assertFalse(break_block["is_working"])
		self.assertFalse(break_block["is_paid"])

		# Timesheet detail must have is_billable = 0 for non-working/non-paid blocks if Timesheet doctype exists
		ts_name = create_timesheet_from_work_block(b_break.name)
		if ts_name and frappe.db.exists("DocType", "Timesheet"):
			ts = frappe.get_doc("Timesheet", ts_name)
			self.assertEqual(ts.time_logs[0].is_billable, 0)
			self.assertEqual(ts.time_logs[0].activity_type, "Break")

	def test_project_inherited_from_task_to_block_and_timesheet(self):
		from unittest.mock import patch, MagicMock
		from omnitrack.api import create_timesheet_from_work_block

		# 1. Planned Work Block automatically inherits project from Task.project
		with patch("frappe.db.exists", side_effect=lambda dt, name=None: True if dt in ("DocType", "Task", "Project", "Timesheet") else False), \
		     patch("frappe.db.get_value", side_effect=lambda dt, nm, fld=None: "PROJ-ALPHA-100" if dt == "Task" and fld == "project" else "Administrator"):
			b = _block(task="TASK-2026-999", project=None)
			b.resolve_project_from_task()
			self.assertEqual(b.project, "PROJ-ALPHA-100")

		# 2. When creating a Timesheet, it is connected to the single project (parent_project)
		# and child time_logs inherit both project and task
		b = _block(task="TASK-2026-999", project="PROJ-ALPHA-100", deliverable_notes="Develop timesheet sync").insert()

		mock_ts = MagicMock()
		mock_ts.name = "TS-2026-00042"
		mock_ts.time_logs = []
		def fake_append(tbl, row):
			mock_ts.time_logs.append(row)
		mock_ts.append = fake_append

		def fake_exists(dt, name=None):
			if dt == "DocType":
				return name in ("Timesheet", "Planned Work Block")
			return True

		with patch("frappe.db.exists", side_effect=fake_exists), \
		     patch("frappe.new_doc", return_value=mock_ts), \
		     patch("omnitrack.api.get_timesheet_sync_mode", return_value="Immediate"):
			ts_name = create_timesheet_from_work_block(b.name)
			self.assertEqual(ts_name, "TS-2026-00042")
			self.assertEqual(mock_ts.parent_project, "PROJ-ALPHA-100")
			self.assertEqual(len(mock_ts.time_logs), 1)
			self.assertEqual(mock_ts.time_logs[0]["project"], "PROJ-ALPHA-100")
			self.assertEqual(mock_ts.time_logs[0]["task"], "TASK-2026-999")

	def test_project_team_and_client_permissions_for_work_blocks(self):
		from unittest.mock import patch
		from omnitrack.permissions import get_work_block_permission_query_conditions, has_work_block_permission

		b = _block(employee="teammate@example.com", project="PROJ-BETA-200")

		# 1. Project Owner / Manager has permission
		with patch("frappe.get_roles", return_value=["OmniTrack User"]), \
		     patch("frappe.db.exists", return_value=True), \
		     patch("frappe.db.get_value", return_value="lead@example.com"):
			can_lead_access = has_work_block_permission(b, user="lead@example.com")
			self.assertTrue(can_lead_access)

		# 2. Client linked to project customer has permission
		with patch("frappe.get_roles", return_value=["OmniTrack Client"]), \
		     patch("frappe.db.exists", return_value=True), \
		     patch("frappe.db.get_value", return_value="client@acme.org"):
			can_client_access = has_work_block_permission(b, user="client@acme.org")
			self.assertTrue(can_client_access)

		# 3. Query conditions include project query for team
		with patch("frappe.get_roles", return_value=["OmniTrack User"]), \
		     patch("frappe.db.exists", return_value=True):
			cond = get_work_block_permission_query_conditions(user="lead@example.com")
			self.assertIn("`project` IN", cond)

	def test_dashboard_kpis_worked_planned_target_and_todo_completion(self):
		from omnitrack.api import get_dashboard_kpis

		today_str = frappe.utils.nowdate()
		b1 = _block(work_date=today_str, duration_hours=4.0, task_nature="Work")
		b1.status = "Completed"
		b1.insert()

		b2 = _block(work_date=today_str, duration_hours=2.0, task_nature="Work")
		b2.status = "In Progress"
		b2.insert()

		kpis = get_dashboard_kpis(employee="Administrator")

		# Day assertions
		self.assertIn("target_hours", kpis["today"])
		self.assertEqual(kpis["today"]["target_hours"], 8.0)
		self.assertIn("todo_completed_pct", kpis["today"])
		self.assertGreaterEqual(kpis["today"]["block_count"], 2)
		self.assertGreaterEqual(kpis["today"]["completed_count"], 1)

		# Week assertions
		self.assertIn("target_hours", kpis["week"])
		self.assertEqual(kpis["week"]["target_hours"], 40.0)
		self.assertIn("adherence_pct", kpis["week"])

		# Month assertions
		self.assertIn("target_hours", kpis["month"])
		self.assertGreater(kpis["month"]["target_hours"], 0)
		self.assertIn("capacity_pct", kpis["month"])

	def test_user_can_log_session_today_and_yesterday(self):
		from unittest.mock import patch
		from omnitrack.api import log_work_session
		today = frappe.utils.nowdate()
		yesterday = frappe.utils.add_days(today, -1)

		b = _block(work_date=today, start_time="10:00:00", end_time="12:00:00", employee="test1@example.com").insert()

		frappe.set_user("test1@example.com")
		try:
			with patch("frappe.get_roles", return_value=["OmniTrack User"]):
				res_today = log_work_session(
					block_name=b.name,
					session_date=today,
					from_time="10:00:00",
					to_time="11:00:00",
					hours=1.0,
					notes="Session today"
				)
				self.assertEqual(res_today["status"], "success")

				# User logging on yesterday succeeds
				res_yesterday = log_work_session(
					block_name=b.name,
					session_date=yesterday,
					from_time="11:00:00",
					to_time="12:00:00",
					hours=1.0,
					notes="Session yesterday"
				)
				self.assertEqual(res_yesterday["status"], "success")
		finally:
			frappe.set_user("Administrator")




	def test_omnitrack_html_tag_balance(self):
		import html.parser
		import os
		import re

		html_path = frappe.get_app_path("omnitrack", "www", "omnitrack.html")
		self.assertTrue(os.path.exists(html_path), f"omnitrack.html not found at {html_path}")

		with open(html_path, "r", encoding="utf-8") as f:
			content = f.read()

		# Strip scripts, styles, and jinja template tags before checking HTML tag balance
		cleaned = re.sub(r"<script\b[^<]*(?:(?!<\/script>)<[^<]*)*<\/script>", "", content, flags=re.IGNORECASE)
		cleaned = re.sub(r"<style\b[^<]*(?:(?!<\/style>)<[^<]*)*<\/style>", "", cleaned, flags=re.IGNORECASE)
		cleaned = re.sub(r"{%.*?%}", "", cleaned)
		cleaned = re.sub(r"{{.*?}}", "", cleaned)

		void_elements = {
			"area", "base", "br", "col", "embed", "hr", "img", "input",
			"link", "meta", "param", "source", "track", "wbr"
		}

		class TagBalanceParser(html.parser.HTMLParser):
			def __init__(self):
				super().__init__()
				self.stack = []
				self.errors = []

			def handle_starttag(self, tag, attrs):
				tag_lower = tag.lower()
				if tag_lower not in void_elements:
					self.stack.append((tag_lower, self.getpos()))

			def handle_endtag(self, tag):
				tag_lower = tag.lower()
				if tag_lower in void_elements:
					return
				if not self.stack:
					self.errors.append(f"Unexpected closing tag </{tag}> at line {self.getpos()[0]}")
					return
				last_tag, pos = self.stack.pop()
				if last_tag != tag_lower:
					self.errors.append(
						f"Mismatched tag: expected </{last_tag}> (opened line {pos[0]}), got </{tag}> at line {self.getpos()[0]}"
					)

		parser = TagBalanceParser()
		parser.feed(cleaned)

		self.assertEqual(len(parser.errors), 0, f"HTML parser encountered errors: {parser.errors[:5]}")
		self.assertEqual(len(parser.stack), 0, f"Unclosed HTML tags remaining: {parser.stack[-5:]}")

	def test_omnitrack_template_setup_exports(self):
		import os
		import re

		html_path = frappe.get_app_path("omnitrack", "www", "omnitrack.html")
		self.assertTrue(os.path.exists(html_path), f"omnitrack.html not found at {html_path}")

		with open(html_path, "r", encoding="utf-8") as f:
			content = f.read()

		match = re.search(r"return\s*\{([^}]+)\};\s*\}\s*\n\s*\}\);", content)
		self.assertIsNotNone(match, "setup() return block not found in omnitrack.html")

		exports = set(
			x.strip().split(":")[0].strip()
			for x in match.group(1).split(",")
			if x.strip() and not x.strip().startswith("//")
		)

		required_exports = [
			"dashboardKPIs",
			"updateDashboardKPIs",
			"sessionNotesList",
			"sessionNotesRows",
			"newSessionPoint",
			"addSessionPoint",
			"removeSessionPoint",
			"onLogRowKey",
			"onSessionToolbarKey",
			"toggleTrack",
			"discardSession",
			"discardConfirm",
			"isTracking",
			"formattedTime",
			"trackerBlockName",
			"trackerBoundBlock",
			"getBlockTimingInfo",
			"isBlockLocked",
			"canLogTimesheet",
			"formatAmPm",
			"fetchWorkstationData",
			"syncActiveSession",
			"restoreActiveSession",
			"showAdjustModal",
			"adjustForm",
			"openAdjustModal",
			"applyAdjustedStartTime",
			"submitAdjustedTimesheet",
			"trackerProject",
			"trackerNature",
			"openTodos",
			"todayPlannedBlocks",
			"todoDropdownOpen",
			"todoSearchQuery",
			"todoSearchInput",
			"toggleTodoPicker",
			"filteredOpenTodos",
			"filteredPlannedBlocks",
			"showCustomOption",
			"selectTodoToAutofill",
			"selectPlannedBlock",
			"selectCustomTitle",
			"onTodoSearchEnter",
			"clearSelectedTodo",
			"bindSessionToBlock",
			"reconcileActiveSession",
			"handleRemoteSessionCleared",
			"checkRemoteActiveSession",
			"isSessionElevated",
			"toggleSessionFocus",
			"dayTimeline",
			"bottomBarTimer",
			"showInactivityModal",
			"inactivityMinutes",
			"lastActivityTimeHHMM",
			"suggestedStopHHMM",
			"confirmStillWorking",
			"stopInactivitySessionNow",
			"stopInactivitySessionAtLastEditPlus15",
		]

		missing = [exp for exp in required_exports if exp not in exports]
		self.assertEqual(len(missing), 0, f"Missing required setup() exports in omnitrack.html: {missing}")

	def test_omnitrack_vue_template_render(self):
		"""Compiles and renders the actual omnitrack.html template with the component setup
		state in Node.js, ensuring zero runtime ReferenceErrors or TypeErrors occur during mount/render."""
		import subprocess
		import os

		node_script = """
const fs = require('fs');
const { compile, ref, computed, reactive } = require('vue');
const html = fs.readFileSync('./omnitrack/www/omnitrack.html', 'utf8');

const appStart = html.indexOf('<div id="app"');
const appOpenTagEnd = html.indexOf('>', appStart) + 1;
const scriptStart = html.indexOf('<script', appOpenTagEnd);
const appEnd = html.lastIndexOf('</div>', scriptStart);
const template = html.substring(appOpenTagEnd, appEnd);

let idx = html.lastIndexOf('<script>');
let scriptOpenEnd = idx + '<script>'.length;
let scriptClose = html.indexOf('</script>', scriptOpenEnd);
let scriptContent = html.substring(scriptOpenEnd, scriptClose);

const vm = require('vm');
let compDef = null;
const customVue = {
  createApp: (def) => {
    compDef = def;
    return { config: { errorHandler: null }, component: () => {}, directive: () => {}, mount: () => {} };
  },
  ref: ref, computed: computed, watch: () => {}, onMounted: () => {}, onUnmounted: () => {}, nextTick: (fn) => fn && fn()
};

const context = {
  Vue: customVue, console: console,
  window: {
    OMNITRACK_SESSION: { user: 'admin@example.com', user_fullname: 'Admin', is_manager: true, csrf_token: 'csrf', active_session: null },
    addEventListener: () => {}, removeEventListener: () => {}, matchMedia: () => ({ matches: false }),
    localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
    location: { reload: () => {}, href: '', search: '' },
    setTimeout: setTimeout, clearTimeout: clearTimeout, setInterval: setInterval, clearInterval: clearInterval,
    io: () => ({ on: () => {}, emit: () => {} }),
    OmniTrackSessionBox: { mount: () => ({}), unmount: () => {} }
  },
  document: {
    documentElement: { classList: { add: () => {}, remove: () => {} }, style: {} },
    body: { classList: { add: () => {}, remove: () => {} }, style: {} },
    addEventListener: () => {}, removeEventListener: () => {},
    getElementById: () => null, querySelector: () => null, querySelectorAll: () => []
  },
  fetch: () => Promise.resolve({ ok: true, json: () => Promise.resolve({}) }),
  navigator: { userAgent: 'node' }
};
context.localStorage = context.window.localStorage;
context.globalThis = context;
context.window.window = context.window;
context.window.document = context.document;

vm.runInNewContext(scriptContent, context);
const state = reactive(compDef.setup());
const renderFn = compile(template);
const vnode = renderFn(state, []);
if (!vnode) throw new Error('VNode rendered as null/undefined');
console.log('SUCCESS');
"""
		app_dir = frappe.get_app_path("omnitrack", "..")
		node_path = os.path.join(app_dir, "node_modules")
		env = dict(os.environ, NODE_PATH=node_path)
		proc = subprocess.run(["node", "-e", node_script], cwd=app_dir, env=env, capture_output=True, text=True)
		self.assertEqual(proc.returncode, 0, f"Vue template render test failed in Node.js:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}")
		self.assertIn("SUCCESS", proc.stdout)



	def test_adjust_timesheet_timing_and_temporal_permissions(self):
		from unittest.mock import patch
		from omnitrack.api import quick_timer_punch, log_work_session
		today = frappe.utils.nowdate()
		yesterday = frappe.utils.add_days(today, -1)
		two_days_ago = frappe.utils.add_days(today, -15)  # the 16th day back, past the 15-day window

		frappe.set_user("test1@example.com")
		try:
			with patch("frappe.get_roles", return_value=["OmniTrack User"]):
				# 1. Adjusting timesheet on today succeeds (e.g. 5m earlier / later)
				res_today = quick_timer_punch(
					action="stop",
					work_date=today,
					from_time="09:55:00",
					to_time="10:30:00",
					duration_hours=0.58,
					deliverable_notes="Adjusted focus session today"
				)
				self.assertEqual(res_today["status"], "success")
				b_today = frappe.get_doc("Planned Work Block", res_today["block"])
				self.assertEqual(str(b_today.work_date), today)
				from omnitrack.api import _time_str
				self.assertEqual(_time_str(b_today.start_time), "09:55:00")
				self.assertEqual(_time_str(b_today.end_time), "10:30:00")
				self.assertEqual(frappe.utils.flt(b_today.duration_hours), 0.58)

				# 2. Adjusting timesheet on yesterday succeeds
				res_yesterday = quick_timer_punch(
					action="stop",
					work_date=yesterday,
					from_time="16:00:00",
					to_time="17:00:00",
					duration_hours=1.0,
					deliverable_notes="Adjusted focus session yesterday"
				)
				self.assertEqual(res_yesterday["status"], "success")
				b_yesterday = frappe.get_doc("Planned Work Block", res_yesterday["block"])
				self.assertEqual(str(b_yesterday.work_date), yesterday)
				self.assertEqual(_time_str(b_yesterday.start_time), "16:00:00")
				self.assertEqual(_time_str(b_yesterday.end_time), "17:00:00")

				# 3. Regular user attempting to adjust before yesterday is blocked
				with self.assertRaises(frappe.PermissionError):
					quick_timer_punch(
						action="stop",
						work_date=two_days_ago,
						from_time="14:00:00",
						to_time="15:00:00",
						duration_hours=1.0,
						deliverable_notes="Attempted backdated adjustment beyond horizon"
					)
		finally:
			frappe.set_user("Administrator")

		# 4. Manager can adjust before yesterday
		with patch("frappe.get_roles", return_value=["OmniTrack Manager", "System Manager"]):
			res_mgr = quick_timer_punch(
				action="stop",
				work_date=two_days_ago,
				from_time="14:00:00",
				to_time="15:00:00",
				duration_hours=1.0,
				deliverable_notes="Manager historical timesheet adjustment"
			)
			self.assertEqual(res_mgr["status"], "success")
			b_mgr = frappe.get_doc("Planned Work Block", res_mgr["block"])
			self.assertEqual(str(b_mgr.work_date), two_days_ago)

	def test_timesheet_without_a_description_is_refused(self):
		"""An hour with nothing written against it cannot be read by a manager, and
		on a client invoice it looks like time billed for no work. Every save path
		must refuse it — including payloads that carry only bullet scaffolding."""
		from omnitrack.api import quick_timer_punch

		for empty in ("", "   ", None, "\u2022 \n\u2022 ", "ab", "- - -"):
			with self.subTest(notes=empty):
				with self.assertRaises(frappe.ValidationError):
					quick_timer_punch(
						action="stop",
						duration_hours=1.0,
						deliverable_notes=empty,
					)

		# The same call with a real description still goes through, so the guard
		# refuses emptiness rather than refusing everything.
		res = quick_timer_punch(
			action="stop",
			duration_hours=1.0,
			deliverable_notes="Reconciled the September invoice batch",
		)
		self.assertEqual(res["status"], "success")
		block = frappe.get_doc("Planned Work Block", res["block"])
		self.assertEqual(block.deliverable_notes, "Reconciled the September invoice batch")

	def test_log_work_session_without_a_description_is_refused(self):
		"""Same rule from the planner side: a session logged against a block is the
		billable record, so it cannot be blank either."""
		from omnitrack.api import log_work_session

		blk = _block(deliverable_notes="Planned block for the session guard")
		blk.insert()

		with self.assertRaises(frappe.ValidationError):
			log_work_session(block_name=blk.name, hours=1.0, notes="")

		log_work_session(blk.name, hours=1.0, notes="Wrote the migration rollback plan")
		blk.reload()
		self.assertEqual(len(blk.sessions), 1)

	def test_get_task_workflow_actions_and_execute(self):
		"""Users can fetch available workflow transitions for a task/todo and execute them."""
		from omnitrack.api import get_task_workflow_actions, execute_task_workflow_action

		todo = frappe.new_doc("ToDo")
		todo.description = "Test task for workflow action execution"
		todo.status = "Open"
		todo.insert(ignore_permissions=True)

		actions = get_task_workflow_actions(doctype="ToDo", docname=todo.name)
		self.assertIsInstance(actions, list)
		self.assertTrue(len(actions) > 0)

		target_act = next((a["action"] for a in actions if "Close" in a["action"] or a["action"] == "Closed"), actions[0]["action"])
		res = execute_task_workflow_action(
			doctype="ToDo",
			docname=todo.name,
			action=target_act,
			comment="Closing task via OmniTrack workflow action test"
		)
		self.assertEqual(res.get("status"), "success")
		self.assertTrue(res.get("new_state"))
		todo.reload()


	def test_execute_task_action_fallback_without_workflow(self):
		"""When no workflow is configured, execute_task_workflow_action cleanly transitions doc.status."""
		from omnitrack.api import execute_task_workflow_action

		todo = frappe.new_doc("ToDo")
		todo.description = "Test fallback without workflow"
		todo.status = "Open"
		todo.insert(ignore_permissions=True)

		with patch("frappe.model.workflow.get_workflow_name", return_value=None), \
		     patch.object(todo.meta, "get_workflow", return_value=None):
			res = execute_task_workflow_action(
				doctype="ToDo",
				docname=todo.name,
				action="Close Task",
				comment="Closing fallback test"
			)
			self.assertEqual(res.get("status"), "success")
			self.assertEqual(res.get("new_state"), "Closed")
			todo.reload()
			self.assertEqual(todo.status, "Closed")

			res_cancel = execute_task_workflow_action(
				doctype="ToDo",
				docname=todo.name,
				action="Cancel Task"
			)
			self.assertEqual(res_cancel.get("status"), "success")
			self.assertEqual(res_cancel.get("new_state"), "Cancelled")
			todo.reload()
			self.assertEqual(todo.status, "Cancelled")

	def test_attach_tasks_and_complete_block_task(self):
		"""Attaching tasks via text and toggling completion updates status and syncs active session."""
		from omnitrack.api import (
			attach_tasks_to_block,
			complete_block_task,
			get_block_tasks,
			sync_active_session,
			get_active_session
		)

		# Ahead of today: a past block's tasks can't be added or taken off
		doc = _block(work_date=frappe.utils.add_days(frappe.utils.nowdate(), 7), start_time="10:00:00", end_time="12:00:00").insert()

		# Attach multiple action items
		res = attach_tasks_to_block(
			block_name=doc.name,
			new_task_subjects="Review OTC data schema\nInvite OTC admin users\nSetup API keys"
		)
		self.assertEqual(res.get("status"), "success")
		self.assertEqual(len(res.get("tasks", [])), 3)

		# Verify get_block_tasks
		tasks_info = get_block_tasks(doc.name)
		self.assertEqual(len(tasks_info["tasks"]), 3)
		task1_ref = tasks_info["tasks"][0]["ref"]

		# Set up active session bound to this block
		import time
		sync_active_session({
			"startTime": int(time.time() * 1000),
			"trackerBlockName": doc.name,
			"sessionNotesList": [],
			"trackerNotes": ""
		}, user="Administrator")

		# Complete task 1
		comp_res = complete_block_task(doc.name, task1_ref, completed=True)
		self.assertEqual(comp_res["status"], "success")
		self.assertEqual(comp_res["task"]["status"], "Completed")

		# Check active session has accomplishment recorded
		sess = get_active_session(user="Administrator")
		self.assertTrue(any("Review OTC data schema" in line for line in (sess.get("sessionNotesList") or [])))

		# Reopen task 1
		reopen_res = complete_block_task(doc.name, task1_ref, completed=False)
		self.assertEqual(reopen_res["task"]["status"], "Open")

	def test_reschedule_unfinished_tasks(self):
		"""Unfinished connected tasks are carried forward into a newly created planned work block."""
		from omnitrack.api import attach_tasks_to_block, complete_block_task, reschedule_unfinished_tasks

		day = frappe.utils.add_days(frappe.utils.nowdate(), 7)
		next_day = frappe.utils.add_days(day, 1)
		doc = _block(work_date=day, start_time="10:00:00", end_time="12:00:00").insert()
		attach_tasks_to_block(
			block_name=doc.name,
			new_task_subjects="Completed item\nUnfinished item 1\nUnfinished item 2"
		)

		doc.reload()
		complete_block_task(doc.name, doc.tasks[0].work_item, completed=True)

		# Reschedule unfinished items
		resched = reschedule_unfinished_tasks(doc.name, target_date=next_day)
		self.assertEqual(resched["status"], "success")
		self.assertEqual(resched["rescheduled_count"], 2)
		self.assertEqual(str(resched["target_date"]), str(next_day))

		# Original block items marked as Rescheduled
		doc.reload()
		self.assertEqual([r.status for r in doc.tasks], ["Completed", "Rescheduled", "Rescheduled"])
		self.assertEqual({r.rescheduled_to for r in doc.tasks[1:]}, {resched["new_block"]})

		# New block has the 2 carried forward items in Open state, the first one as its main task
		new_block = frappe.get_doc("Planned Work Block", resched["new_block"])
		self.assertEqual([r.status for r in new_block.tasks], ["Open", "Open"])
		self.assertEqual(new_block.work_item, new_block.tasks[0].work_item)

	"""Multi-task blocks: the `tasks` child table and its main task (`work_item`).
	Invariants: work_item is always row 1; hours are never counted twice across tasks."""

	def _todos(self, *subjects):
		refs = []
		for subj in subjects:
			td = frappe.get_doc({"doctype": "ToDo", "description": subj, "allocated_to": "Administrator"})
			td.flags.ignore_permissions = True
			td.insert()
			refs.append(f"todo:{td.name}")
		return refs

	def test_work_item_is_always_the_first_task_row(self):
		a, b = self._todos("Main task", "Side task")
		doc = _block(work_item=a)
		doc.append("tasks", {"work_item": b, "subject": "Side task"})
		doc.insert()
		self.assertEqual([r.work_item for r in doc.tasks], [a, b])
		self.assertEqual(doc.tasks[0].reference_doctype, "ToDo")
		self.assertEqual(doc.work_item_label, "Main task")

		# Rows set without a work_item: the first linked row becomes the main task
		doc2 = _block()
		doc2.append("tasks", {"work_item": "item:plain0001", "subject": "Plain note"})
		doc2.append("tasks", {"work_item": b, "subject": "Side task", "reference_doctype": "ToDo",
			"reference_name": b.split(":", 1)[1]})
		doc2.insert()
		self.assertEqual(doc2.work_item, b)
		self.assertEqual(doc2.tasks[0].work_item, b)
		self.assertEqual([r.idx for r in doc2.tasks], [1, 2])

	def test_edit_and_remove_a_blocks_task(self):
		"""The drawer edits a task where it lives and can take it off the block.
		Removing the main task promotes the next row; the ToDo itself stays."""
		from omnitrack.api import get_block_task, update_block_task, remove_block_task

		a, b = self._todos("Main task", "Side task")
		doc = _block(work_item=a, work_date=frappe.utils.add_days(frappe.utils.nowdate(), 7))
		doc.append("tasks", {"work_item": b, "subject": "Side task"})
		doc.insert()

		info = get_block_task(doc.name, a)
		self.assertEqual(info["subject"], "Main task")
		self.assertIn("High", info["priorities"])

		res = update_block_task(doc.name, a, subject="Main task, renamed", due_date="2026-09-12", priority="High")
		self.assertEqual(res["task"]["subject"], "Main task, renamed")
		todo = frappe.get_doc("ToDo", a.split(":", 1)[1])
		self.assertEqual((todo.description, str(todo.date), todo.priority), ("Main task, renamed", "2026-09-12", "High"))
		doc.reload()
		self.assertEqual(doc.work_item_label, "Main task, renamed")

		with self.assertRaises(frappe.ValidationError):
			update_block_task(doc.name, a, subject="  ")
		with self.assertRaises(frappe.ValidationError):
			update_block_task(doc.name, a, priority="Urgent-ish")

		remove_block_task(doc.name, a)
		doc.reload()
		self.assertEqual([r.work_item for r in doc.tasks], [b])
		self.assertEqual(doc.work_item, b)
		self.assertEqual(doc.work_item_label, "Side task")
		self.assertTrue(frappe.db.exists("ToDo", a.split(":", 1)[1]))

		# A past block's plan is history: its tasks can't be added or taken off
		past = _block(work_item=b, work_date=frappe.utils.add_days(frappe.utils.nowdate(), -10)).insert()
		with self.assertRaises(frappe.ValidationError):
			remove_block_task(past.name, b)

	def test_one_task_form_and_block_titles(self):
		"""The task form edits a ToDo wherever it was opened from. Every block holding it
		shows the new name; a title someone gave a block stays theirs."""
		from omnitrack.api import get_task, update_task, update_block_task, remove_block_task
		from omnitrack.api.planner import update_work_block

		a, b = self._todos("Shared task", "Other task")
		name = a.split(":", 1)[1]
		day = frappe.utils.add_days(frappe.utils.nowdate(), 7)
		follows = _block(work_item=a, work_item_label="Shared task", work_date=day).insert()
		titled = _block(work_item=a, work_item_label="Shared task", work_date=day, start_time="13:00:00", end_time="14:00:00")
		titled.append("tasks", {"work_item": b, "subject": "Other task"})
		titled.insert()

		form = get_task("ToDo", name)
		self.assertEqual((form["doctype"], form["subject"]), ("ToDo", "Shared task"))
		self.assertIn("state", form)
		self.assertIsInstance(form["actions"], list)

		# The block's own title: set in the drawer, never blank
		update_work_block(titled.name, work_item_label="  Sprint review  ")
		self.assertEqual(frappe.db.get_value("Planned Work Block", titled.name, "work_item_label"), "Sprint review")
		with self.assertRaises(frappe.ValidationError):
			update_work_block(titled.name, work_item_label="   ")

		update_task("ToDo", name, subject="Shared task, renamed")
		follows.reload()
		titled.reload()
		self.assertEqual(follows.work_item_label, "Shared task, renamed")
		self.assertEqual(titled.work_item_label, "Sprint review")
		self.assertEqual({r.subject for r in titled.tasks if r.work_item == a}, {"Shared task, renamed"})

		update_block_task(titled.name, a, subject="Renamed from the block")
		self.assertEqual(frappe.db.get_value("Planned Work Block", titled.name, "work_item_label"), "Sprint review")
		self.assertEqual(frappe.db.get_value("Planned Work Block", follows.name, "work_item_label"), "Renamed from the block")
		with self.assertRaises(frappe.ValidationError):
			update_task("ToDo", name, subject="  ")

		remove_block_task(titled.name, a)
		self.assertEqual(frappe.db.get_value("Planned Work Block", titled.name, "work_item_label"), "Sprint review")

	def test_only_the_blocks_people_change_its_tasks(self):
		"""Someone outside the block (not its person, creator, partner or a manager)
		can't add, tick, edit or remove its tasks."""
		from omnitrack.api import attach_tasks_to_block, complete_block_task, update_block_task, remove_block_task

		(a,) = self._todos("Main task")
		doc = _block(work_item=a, work_date=frappe.utils.add_days(frappe.utils.nowdate(), 7)).insert()
		calls = [
			lambda: attach_tasks_to_block(doc.name, new_task_subjects="Sneaky"),
			lambda: complete_block_task(doc.name, a, completed=True),
			lambda: update_block_task(doc.name, a, subject="Hijacked"),
			lambda: remove_block_task(doc.name, a),
		]
		frappe.set_user("test1@example.com")
		try:
			with patch("omnitrack.permissions.is_omnitrack_manager", return_value=False):
				for call in calls:
					with self.assertRaises(frappe.PermissionError):
						call()
		finally:
			frappe.set_user("Administrator")

	def test_book_work_block_with_several_tasks(self):
		from omnitrack.api.planner import book_work_block
		a, b, c = self._todos("Write SOP", "Review API", "Ship build")
		day = frappe.utils.add_days(frappe.utils.nowdate(), 1)
		res = book_work_block(day, "10:00:00", "12:00:00", work_items=frappe.as_json([a, b, c, b]))
		doc = frappe.get_doc("Planned Work Block", res["name"])
		self.assertEqual(doc.work_item, a)
		self.assertEqual(doc.work_item_label, "Write SOP")
		self.assertEqual([r.work_item for r in doc.tasks], [a, b, c])  # duplicates dropped

		# A single ToDo booking gets the ToDo's text as its label (the old code dropped it)
		res2 = book_work_block(day, "13:00:00", "14:00:00", work_item=c)
		self.assertEqual(frappe.db.get_value("Planned Work Block", res2["name"], "work_item_label"), "Ship build")

	def test_team_booking_copies_every_task(self):
		from omnitrack.api.planner import book_work_block
		a, b = self._todos("Pair task A", "Pair task B")
		mate = frappe.db.get_value("User", {"name": ["not in", ["Administrator", "Guest"]], "enabled": 1}, "name")
		if not mate:
			self.skipTest("needs a second enabled user")
		day = frappe.utils.add_days(frappe.utils.nowdate(), 1)
		res = book_work_block(day, "15:00:00", "16:00:00", work_items=[a, b], assignees=[mate])
		self.assertEqual(len(res["created_blocks"]), 2)
		team = frappe.get_doc("Planned Work Block", res["created_blocks"][1])
		self.assertEqual(team.employee, mate)
		self.assertEqual([r.work_item for r in team.tasks], [a, b])

	def test_booked_hours_split_across_a_blocks_tasks(self):
		from omnitrack.api.tasks import get_assigned_tasks
		a, b = self._todos("Split hours A", "Split hours B")
		doc = _block(work_date=frappe.utils.add_days(frappe.utils.nowdate(), 1),
			start_time="09:00:00", end_time="11:00:00", work_item=a)
		doc.append("tasks", {"work_item": b, "subject": "Split hours B"})
		doc.insert()
		rows = {t["ref"]: t for t in get_assigned_tasks()["tasks"]}
		self.assertEqual(rows[a]["booked_hours"], 1.0)
		self.assertEqual(rows[b]["booked_hours"], 1.0)

	def test_reschedule_work_block_non_destructive_lineage(self):
		from omnitrack.api import reschedule_work_block
		today = frappe.utils.nowdate()
		tomorrow = frappe.utils.add_days(today, 1)

		original = _block(
			work_date=today,
			start_time="21:30:00",
			end_time="22:30:00",
			deliverable_notes="Weekly Strategy Call"
		).insert()

		res = reschedule_work_block(
			block_name=original.name,
			new_date=tomorrow,
			new_start_time="10:00:00",
			new_end_time="11:00:00"
		)
		self.assertEqual(res["status"], "success")
		self.assertEqual(res["original"], original.name)
		cloned_name = res["rescheduled_to"]

		# Original block must remain in place with Rescheduled status
		original.reload()
		self.assertEqual(original.status, "Rescheduled")
		self.assertEqual(str(original.work_date), str(today))
		self.assertEqual(str(original.start_time), "21:30:00")
		self.assertEqual(original.rescheduled_to, cloned_name)

		# Cloned block must be at target time slot with status Planned and link to original
		clone = frappe.get_doc("Planned Work Block", cloned_name)
		self.assertEqual(clone.status, "Planned")
		self.assertEqual(str(clone.work_date), str(tomorrow))
		self.assertEqual(str(clone.start_time), "10:00:00")
		self.assertEqual(str(clone.end_time), "11:00:00")
		self.assertEqual(clone.rescheduled_from, original.name)

	def test_cancel_work_block_with_structured_reason(self):
		from omnitrack.api import update_work_block
		today = frappe.utils.nowdate()

		block = _block(
			work_date=today,
			start_time="14:00:00",
			end_time="15:00:00",
			deliverable_notes="Client Touchpoint"
		).insert()

		res = update_work_block(
			block_name=block.name,
			status="Cancelled",
			cancel_reason="Client No-Show"
		)
		self.assertEqual(res["status"], "success")

		block.reload()
		self.assertEqual(block.status, "Cancelled")
		self.assertEqual(block.cancel_reason, "Client No-Show")

	def test_mark_past_unworked_blocks_missed_cron(self):
		from omnitrack.api import mark_past_unworked_blocks_missed
		past_date = "2026-09-01"

		# Create an unworked past block
		past_block = _block(
			work_date=past_date,
			start_time="10:00:00",
			end_time="11:00:00",
			status="Planned"
		)
		past_block.flags.ignore_past_block_lock = True
		past_block.insert()

		mark_past_unworked_blocks_missed()

		past_block.reload()
		self.assertEqual(past_block.status, "Missed")

	def test_switch_active_session_atomic(self):
		"""Invariant: Switching active sessions atomically logs elapsed time on the prior
		block and begins a live session on the target block within one transaction."""
		from datetime import datetime
		from frappe.utils import nowdate, flt
		from omnitrack.api import switch_active_session, sync_active_session, get_active_session
		today = nowdate()

		block_a = _block(work_date=today, start_time="09:00:00", end_time="10:00:00", status="In Progress")
		block_a.insert()
		block_b = _block(work_date=today, start_time="10:00:00", end_time="11:00:00", status="Planned")
		block_b.insert()

		now_ms = int(datetime.now().timestamp() * 1000)
		start_ms = now_ms - (15 * 60 * 1000)
		sync_active_session(session_data={
			"startTime": start_ms,
			"trackerBlockName": block_a.name,
			"status": "active"
		})

		res = switch_active_session(
			target_block=block_b.name,
			current_session_notes="Wrapping up sprint testing on block A"
		)

		self.assertEqual(res["status"], "success")
		self.assertEqual(res["previous_block"], block_a.name)
		self.assertEqual(res["switched_to"], block_b.name)
		self.assertGreater(res["elapsed_hours"], 0)

		block_a.reload()
		self.assertGreater(flt(block_a.actual_hours), 0)

		active = get_active_session()
		self.assertIsNotNone(active)
		self.assertEqual(active.get("status"), "active")
		self.assertEqual(active.get("trackerBlockName"), block_b.name)

	def test_quantitative_output_metrics_persistence(self):
		"""Phase 2 Invariant: Planned Work Block and Work Session accurately persist
		countable output metrics and KPI tags."""
		from frappe.utils import nowdate, flt
		from omnitrack.api import quick_timer_punch
		today = nowdate()

		metrics_payload = [
			{"metric_type": "Records Processed", "quantity": 216, "unit": "Students", "reference_id": "Mesa/Miramar"},
			{"metric_type": "PR Merged / Reviewed", "quantity": 3, "unit": "PRs", "reference_id": "#342"}
		]

		res = quick_timer_punch(
			action="stop",
			work_date=today,
			duration_hours=1.5,
			deliverable_notes="Imported 216 student records and reviewed PRs",
			output_metrics=metrics_payload
		)
		self.assertEqual(res["status"], "success")

		doc = frappe.get_doc("Planned Work Block", res["block"])
		self.assertEqual(len(doc.output_metrics), 2)
		self.assertEqual(flt(doc.output_metrics[0].quantity), 216.0)
		self.assertEqual(doc.output_metrics[0].unit, "Students")
		self.assertEqual(doc.output_metrics[0].reference_id, "Mesa/Miramar")
		self.assertEqual(flt(doc.output_metrics[1].quantity), 3.0)
		self.assertEqual(doc.output_metrics[1].unit, "PRs")

	def test_retroactive_catch_up_session(self):
		"""Phase 3 Invariant: Flow-state catch-up logging records sessions for today
		and yesterday, while blocking pre-yesterday dates for standard users."""
		from frappe.utils import nowdate, add_days, getdate
		from omnitrack.api import log_catch_up_session
		today = nowdate()
		yesterday = str(getdate(add_days(today, -1)))
		two_days_ago = str(getdate(add_days(today, -15)))  # the 16th day back, past the 15-day window

		# 1. Today succeeds
		res_today = log_catch_up_session(
			work_date=today,
			from_time="14:00:00",
			to_time="15:30:00",
			duration_hours=1.5,
			deliverable_notes="Deep flow debugging authentication bridge"
		)
		self.assertEqual(res_today["status"], "success")

		# 2. Yesterday succeeds
		res_yest = log_catch_up_session(
			work_date=yesterday,
			from_time="10:00:00",
			to_time="11:00:00",
			duration_hours=1.0,
			deliverable_notes="Yesterday retrospective review"
		)
		self.assertEqual(res_yest["status"], "success")

		# 3. Two days ago is blocked for non-manager
		frappe.set_user("test_user_no_emp@ommnomi.local")
		try:
			with self.assertRaises(frappe.PermissionError):
				log_catch_up_session(
					work_date=two_days_ago,
					from_time="09:00:00",
					to_time="10:00:00",
					duration_hours=1.0,
					deliverable_notes="Attempted backdated catch-up entry"
				)
		finally:
			frappe.set_user("Administrator")

	def test_heartbeat_and_duration_extension(self):
		"""Phase 4 Invariant: Active running sessions can refresh heartbeat and extend
		planned block duration via lock-screen/mobile actions."""
		from datetime import datetime
		from frappe.utils import nowdate, flt
		from omnitrack.api import sync_active_session, heartbeat_active_session, extend_active_block_duration
		today = nowdate()

		block = _block(work_date=today, start_time="14:00:00", end_time="15:00:00", duration_hours=1.0)
		block.insert()

		now_ms = int(datetime.now().timestamp() * 1000)
		sync_active_session(session_data={
			"startTime": now_ms,
			"trackerBlockName": block.name,
			"status": "active"
		})

		# Heartbeat updates lastActivityTime
		hb_res = heartbeat_active_session()
		self.assertEqual(hb_res["status"], "success")

		# Extend block duration by 30 minutes
		ext_res = extend_active_block_duration(extend_minutes=30)
		self.assertEqual(ext_res["status"], "success")
		block.reload()
		self.assertEqual(flt(block.duration_hours), 1.5)
		self.assertEqual(str(block.end_time), "15:30:00")


	def test_configurable_horizon_and_grace_hours(self):
		"""Admin-configured log_days_back and grace hours widen the timesheet and block windows."""
		from omnitrack.api import log_work_session, update_work_block
		from omnitrack.permissions import get_timesheet_modification_horizon_hours, get_past_block_lock_grace_hours

		# By default an employee logs the last 15 days (360 hours) and grace is 24 hours
		self.assertEqual(get_timesheet_modification_horizon_hours(), 15 * 24)
		self.assertEqual(get_past_block_lock_grace_hours(), 24)

		# 1. Widening the window to 30 days lets an employee log 20 days back
		three_days_ago = str(frappe.utils.getdate(frappe.utils.add_days(frappe.utils.nowdate(), -20)))
		with patch.object(frappe.db, "get_single_value", side_effect=lambda dt, fn: 30 if fn == "log_days_back" else (None if fn == "payroll_closed_through" else 24)):
			self.assertEqual(get_timesheet_modification_horizon_hours(), 30 * 24)
			doc = _block(employee="test_user_no_emp@ommnomi.local", work_date=three_days_ago, start_time="10:00:00", end_time="12:00:00")
			doc.flags.ignore_past_block_lock = True
			doc.insert()

			frappe.set_user("test_user_no_emp@ommnomi.local")
			try:
				# 20 days ago succeeds because the window is 30 days
				res = log_work_session(
					block_name=doc.name,
					session_date=three_days_ago,
					from_time="10:00:00",
					to_time="11:30:00",
					hours=1.5,
					notes="Log 20 days back under a 30-day window"
				)
				self.assertEqual(res["status"], "success")
			finally:
				frappe.set_user("Administrator")

		# 2. Test expanding past block grace hours to 48 hours (allows editing yesterday's block)
		yesterday = str(frappe.utils.getdate(frappe.utils.add_days(frappe.utils.nowdate(), -1)))
		yest_block = _block(work_date=yesterday, start_time="22:00:00", end_time="23:30:00", deliverable_notes="Initial note")
		yest_block.flags.ignore_past_block_lock = True
		yest_block.insert()

		# With 48h grace period, updating yesterday's plan (notes / times) succeeds
		with patch.object(frappe.db, "get_single_value", side_effect=lambda dt, fn: None if fn == "payroll_closed_through" else 48):
			self.assertEqual(get_past_block_lock_grace_hours(), 48)
			up_res = update_work_block(
				block_name=yest_block.name,
				deliverable_notes="Updated note within 48h grace window"
			)
			self.assertEqual(up_res["status"], "success")
			yest_block.reload()
			self.assertEqual(yest_block.deliverable_notes, "Updated note within 48h grace window")

	def test_submitted_timesheet_auto_amendment_on_session_update_and_delete(self):
		from omnitrack.api import (
			log_work_session,
			update_work_session,
			delete_work_session,
			create_timesheet_from_work_block,
		)

		if not frappe.db.exists("DocType", "Timesheet"):
			return

		# 1. Create a block and log a session
		block = _block(work_date=frappe.utils.nowdate(), start_time="10:00:00", end_time="12:00:00").insert()
		log_res = log_work_session(
			block_name=block.name,
			from_time="10:00:00",
			to_time="11:30:00",
			hours=1.5,
			notes="Initial engineering session"
		)
		self.assertEqual(log_res["status"], "success")
		block.reload()
		session = block.sessions[0]

		# 2. Generate and submit timesheet
		ts_name = create_timesheet_from_work_block(block.name)
		self.assertTrue(bool(ts_name))
		ts = frappe.get_doc("Timesheet", ts_name)
		ts.flags.ignore_permissions = True
		ts.submit()
		self.assertEqual(ts.docstatus, 1)

		# 3. Update session (change hours to 2.0 and update notes)
		up_res = update_work_session(
			session_name=session.name,
			block_name=block.name,
			from_time="10:00:00",
			to_time="12:00:00",
			hours=2.0,
			notes="Expanded engineering session"
		)
		self.assertEqual(up_res["status"], "success")
		block.reload()
		self.assertEqual(block.actual_hours, 2.0)

		# Verify old timesheet was cancelled and amended timesheet created & submitted
		old_ts = frappe.get_doc("Timesheet", ts_name)
		self.assertEqual(old_ts.docstatus, 2, "Original submitted timesheet must be cancelled on update")

		new_ts_name = block.timesheet
		self.assertNotEqual(new_ts_name, ts_name, "Block must point to newly amended timesheet")
		new_ts = frappe.get_doc("Timesheet", new_ts_name)
		self.assertEqual(new_ts.docstatus, 1, "Amended timesheet must be re-submitted")
		self.assertEqual(new_ts.amended_from, ts_name, "Amended timesheet must link to original")
		self.assertEqual(len(new_ts.time_logs), 1)
		self.assertEqual(flt(new_ts.time_logs[0].hours), 2.0)
		self.assertIn("Expanded engineering session", new_ts.time_logs[0].description)

		# 4. Delete session -> should cancel timesheet and clear block.timesheet
		del_res = delete_work_session(session_name=session.name, block_name=block.name)
		self.assertEqual(del_res["status"], "success")
		block.reload()
		self.assertEqual(block.actual_hours, 0)
		self.assertEqual(block.status, "Planned")
		self.assertIsNone(block.timesheet)

		cancelled_amended_ts = frappe.get_doc("Timesheet", new_ts_name)
		self.assertEqual(cancelled_amended_ts.docstatus, 2, "Amended timesheet must be cancelled when all sessions are deleted")



	def test_task_kpi_target_and_cumulative_rollup(self):
		from omnitrack.api import log_work_session, update_task_kpi_progress

		if not frappe.db.exists("DocType", "Task"):
			return

		# Create a task with KPI target
		task = frappe.new_doc("Task")
		task.subject = "Test Student Enrollment KPI Task"
		task.status = "Open"
		if frappe.get_meta("Task").has_field("custom_kpi_target_quantity"):
			task.custom_kpi_name = "Enrollments"
			task.custom_kpi_target_quantity = 100.0
			task.custom_kpi_unit = "Students"
		task.flags.ignore_permissions = True
		task.flags.ignore_mandatory = True
		task.insert()

		# Book block linked to task
		res = _book_for_logged_time(
			work_date=frappe.utils.nowdate(),
			start_time="09:00:00",
			end_time="10:00:00",
			task=task.name,
			work_item=task.name,
			employee="Administrator"
		)
		block_name = res["name"]

		# Log session with output metrics
		log_work_session(
			block_name=block_name,
			from_time="09:00:00",
			to_time="10:00:00",
			hours=1.0,
			notes="Enrolled 25 students",
			session_date=frappe.utils.nowdate(),
			output_metrics=[{"metric_type": "Enrollments", "quantity": 25.0, "unit": "Students"}]
		)

		task.reload()
		if frappe.get_meta("Task").has_field("custom_kpi_completed_quantity"):
			self.assertEqual(flt(task.custom_kpi_completed_quantity), 25.0)
			self.assertEqual(flt(task.custom_kpi_progress_percent), 25.0)

		# Log second block and metrics
		res2 = _book_for_logged_time(
			work_date=frappe.utils.nowdate(),
			start_time="11:00:00",
			end_time="12:00:00",
			task=task.name,
			work_item=task.name,
			employee="Administrator"
		)
		log_work_session(
			block_name=res2["name"],
			from_time="11:00:00",
			to_time="12:00:00",
			hours=1.0,
			notes="Enrolled 50 students",
			session_date=frappe.utils.nowdate(),
			output_metrics=[{"metric_type": "Enrollments", "quantity": 50.0, "unit": "Students"}]
		)

		task.reload()
		if frappe.get_meta("Task").has_field("custom_kpi_completed_quantity"):
			self.assertEqual(flt(task.custom_kpi_completed_quantity), 75.0)
			self.assertEqual(flt(task.custom_kpi_progress_percent), 75.0)

	def test_get_pending_team_approvals_and_bulk_approval(self):
		from omnitrack.api import log_work_session, get_pending_team_approvals, approve_work_blocks

		res = _book_for_logged_time(
			work_date=frappe.utils.nowdate(),
			start_time="13:00:00",
			end_time="14:00:00",
			work_item_label="Pending Approval Test Block",
			employee="Administrator"
		)
		b_name = res["name"]

		log_work_session(
			block_name=b_name,
			from_time="13:00:00",
			to_time="14:00:00",
			hours=1.0,
			notes="Finished session awaiting approval",
			session_date=frappe.utils.nowdate()
		)

		# Query pending approvals
		pending = get_pending_team_approvals(work_date=frappe.utils.nowdate())
		pending_names = [b["name"] for b in pending]
		self.assertIn(b_name, pending_names, "Unapproved logged block must be in pending approvals")

		# Approve via approve_work_blocks
		app_res = approve_work_blocks(block_names=[b_name])
		self.assertEqual(app_res["status"], "success")

		# Ensure no longer in pending approvals
		pending_after = get_pending_team_approvals(work_date=frappe.utils.nowdate())
		pending_after_names = [b["name"] for b in pending_after]
		self.assertNotIn(b_name, pending_after_names, "Approved block must not appear in pending approvals")

		b_doc = frappe.get_doc("Planned Work Block", b_name)
		self.assertEqual(b_doc.approval_status, "Approved")
		self.assertEqual(b_doc.approved_by, "Administrator")

	def test_multi_device_clock_skew_and_future_tolerance(self):
		"""Ensures get_active_session does not prematurely evict sessions with near-future/skewed start times."""
		from datetime import datetime
		from omnitrack.api import sync_active_session, get_active_session
		now_ms = datetime.now().timestamp() * 1000
		future_start = now_ms + (300 * 1000) # 5 minutes in future due to device clock skew or on-time start
		session_data = {
			"startTime": future_start,
			"selectedNature": "Work",
			"selectedProject": "PROJ-TEST",
			"trackerNotes": "Clock skew resilience test",
			"trackerBlockName": None,
			"status": "active"
		}
		res = sync_active_session(session_data=session_data, user="Administrator")
		self.assertEqual(res.get("status"), "success")

		active = get_active_session(user="Administrator")
		self.assertIsNotNone(active, "Active session with 5m clock skew must not be evicted")
		self.assertEqual(active.get("trackerNotes"), "Clock skew resilience test")

		# Clearing active session removes it from Redis and defaults
		clear_res = sync_active_session(session_data=None, user="Administrator")
		self.assertEqual(clear_res.get("status"), "cleared")
		self.assertIsNone(get_active_session(user="Administrator"), "Active session must be cleared")

	def test_timesheet_booking_continuous_improvement_and_reconciliation(self):
		"""Ensures work block booking and full timesheet logging accurately derive hours and status."""
		from omnitrack.api import log_work_session
		res = _book_for_logged_time(
			work_date=frappe.utils.nowdate(),
			start_time="10:08:00",
			end_time="18:30:00",
			work_item_label="OmniTrack Application Continuous Improvement",
			deliverable_notes="Continuous improvement and multi-device session hardening",
			task_nature="Work",
			employee="Administrator"
		)
		b_name = res["name"]
		self.assertEqual(res["duration_hours"], 8.37)

		log_work_session(
			block_name=b_name,
			from_time="10:08:00",
			to_time="18:30:00",
			hours=8.37,
			session_date=frappe.utils.nowdate(),
			notes="Continuous improvement and multi-device session hardening",
			logged_via="Stopwatch"
		)

		b_doc = frappe.get_doc("Planned Work Block", b_name)
		self.assertEqual(b_doc.status, "Completed")
		self.assertEqual(b_doc.duration_hours, 8.37)
		self.assertEqual(b_doc.actual_hours, 8.37)
		self.assertEqual(len(b_doc.sessions), 1)
		self.assertEqual(str(b_doc.sessions[0].from_time), "10:08:00")
		self.assertEqual(str(b_doc.sessions[0].to_time), "18:30:00")

	def test_html_multi_device_resilience_invariants(self):
		"""Ensures omnitrack.html contains clock skew absorption, non-destructive sync, and LAN IP detection."""
		import os
		html_path = frappe.get_app_path("omnitrack", "www", "omnitrack.html")
		self.assertTrue(os.path.exists(html_path))
		with open(html_path, "r", encoding="utf-8") as f:
			html = f.read()

		# 1. Clock skew resilience in restoreActiveSession
		self.assertIn("serverHeartbeat", html)
		self.assertIn("serverElapsed", html)
		self.assertIn("clockSkewMs", html)
		self.assertIn("Math.max(0, Math.max(serverElapsed, localElapsed))", html)

		# 2. Block status reconciliation does NOT kill server active session
		self.assertNotIn("matched.status === 'Completed')) {\n            markSessionEnded();\n            localStorage.removeItem('omnitrack_active_session');\n            postJSON('sync_active_session', { session_data: null })", html)
		self.assertIn("matched.status = 'In Progress';", html)

		# 3. Socket.IO LAN IP detection for mobile devices on Wi-Fi
		self.assertIn("/^192\\.168\\./", html)
		self.assertIn("/^10\\./", html)
		self.assertIn("/^172\\.(1[6-9]|2[0-9]|3[0-1])\\./", html)

	def tearDown(self):
		frappe.db.rollback()

	def test_a_block_with_a_live_session_is_never_approved(self):
		"""Invariant: a session still running on a block is not a timesheet yet, so
		approve_work_blocks refuses the block until the session stops. Uses its own user:
		Administrator's active session may be someone's real, running one."""
		from datetime import datetime
		from omnitrack.api.timesheet import approve_work_blocks
		owner = "recording-invariant@example.com"
		if not frappe.db.exists("User", owner):
			frappe.get_doc({"doctype": "User", "email": owner, "first_name": "Recording", "send_welcome_email": 0}).insert(ignore_permissions=True)
		block = _block(employee=owner, work_date=frappe.utils.nowdate(), status="In Progress")
		block.insert()
		live = {"startTime": int(datetime.now().timestamp() * 1000), "trackerBlockName": block.name, "status": "active"}
		frappe.cache.hset("omnitrack:active_session", owner, live)
		try:
			with self.assertRaises(frappe.ValidationError):
				approve_work_blocks(block_names=[block.name])
			self.assertNotEqual(frappe.db.get_value("Planned Work Block", block.name, "approval_status"), "Approved")
		finally:
			frappe.cache.hdel("omnitrack:active_session", owner)
		# Once the session stops, the same block can be approved
		res = approve_work_blocks(block_names=[block.name])
		self.assertEqual([r["block_name"] for r in res["approved_blocks"]], [block.name])
		self.assertEqual(res["still_recording"], [])

	def test_rescheduling_a_recording_block_moves_the_plan_not_the_session(self):
		"""Invariant: rescheduling a block while its session runs moves the plan to the new
		slot; the session keeps recording on the original, which takes the time it logs."""
		from datetime import datetime
		from frappe.utils import add_days, nowdate
		from omnitrack.api.planner import reschedule_work_block
		from omnitrack.api.stopwatch import get_active_session
		owner = "recording-invariant@example.com"
		if not frappe.db.exists("User", owner):
			frappe.get_doc({"doctype": "User", "email": owner, "first_name": "Recording", "send_welcome_email": 0}).insert(ignore_permissions=True)
		block = _block(employee=owner, work_date=nowdate(), status="In Progress")
		block.insert()
		live = {"startTime": int(datetime.now().timestamp() * 1000), "trackerBlockName": block.name, "status": "active"}
		frappe.cache.hset("omnitrack:active_session", owner, live)
		try:
			res = reschedule_work_block(block.name, new_date=add_days(nowdate(), 1), new_start_time="14:00:00", new_end_time="15:00:00")
			self.assertEqual(get_active_session(user=owner)["trackerBlockName"], block.name)
		finally:
			frappe.cache.hdel("omnitrack:active_session", owner)
		moved = frappe.get_doc("Planned Work Block", res["rescheduled_to"])
		self.assertEqual((moved.status, moved.rescheduled_from, len(moved.sessions)), ("Planned", block.name, 0))
		# The session stops and logs on the original, which stays marked Rescheduled
		block.reload()
		block.append("sessions", {"session_date": nowdate(), "from_time": "09:00:00", "to_time": "09:30:00", "hours": 0.5, "notes": "Started before the plan moved"})
		block.save()
		self.assertEqual((block.status, block.rescheduled_to, block.actual_hours), ("Rescheduled", moved.name, 0.5))


def run_test_workflow_actions():
	"""Standalone runner for workflow action tests."""
	test_case = TestPlannedWorkBlock()
	test_case.setUp()
	try:
		test_case.test_get_task_workflow_actions_and_execute()
		test_case.test_execute_task_action_fallback_without_workflow()
		print("SUCCESS: all workflow action tests passed!")
	finally:
		test_case.tearDown()
