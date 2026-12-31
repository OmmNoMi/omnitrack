# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

import time
from datetime import datetime, timedelta
from unittest.mock import patch
import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, flt, get_datetime, nowdate

from omnitrack.api.timesheet import _session_window
from omnitrack.api import (
	get_active_session,
	get_workstation_data,
	log_work_session,
	quick_timer_punch,
	switch_active_session,
	sync_active_session,
)


def _block(**kwargs):
	defaults = {
		"doctype": "Planned Work Block",
		"work_date": nowdate(),
		"start_time": "09:00:00",
		"end_time": "12:00:00",
		"task_nature": "Work",
		"employee": "Administrator",
	}
	defaults.update(kwargs)
	doc = frappe.get_doc(defaults)
	doc.flags.ignore_permissions = True
	doc.flags.ignore_links = True
	return doc


class TestStopwatch(FrappeTestCase):
	def setUp(self):
		super().setUp()
		frappe.cache.hdel("omnitrack:active_session", "Administrator")
		frappe.db.delete("DefaultValue", {"defkey": "omnitrack_active_session", "parent": "Administrator"})
		commit_patcher = patch("frappe.db.commit")
		commit_patcher.start()
		self.addCleanup(commit_patcher.stop)

	def test_multi_device_active_session_sync(self):
		"""Cross-device session sync: Computer starts, mobile sees and appends lines."""
		start_ms = int(time.time() * 1000)

		# 1. Start / sync session from device A (computer)
		session_payload = {
			"startTime": start_ms,
			"selectedNature": "Work",
			"selectedProject": "PROJ-TEST",
			"trackerNotes": "Cross-device planning session",
			"trackerBlockName": "TEST-BLOCK-1",
			"sessionNotesList": ["Initial task item from computer"],
			"status": "active"
		}
		res = sync_active_session(session_payload)
		self.assertEqual(res["status"], "success")

		# 2. Query active session as device B (mobile phone)
		active = get_active_session()
		self.assertIsNotNone(active)
		self.assertEqual(active["trackerNotes"], "Cross-device planning session")
		self.assertEqual(active["sessionNotesList"], ["Initial task item from computer"])

		# Verify workstation data includes the active session
		ws_data = get_workstation_data()
		self.assertIn("active_session", ws_data)
		self.assertEqual(ws_data["active_session"]["trackerBlockName"], "TEST-BLOCK-1")

		# 3. Add more lines from device B (mobile phone)
		session_payload["sessionNotesList"].append("Second task item from mobile outside")
		res_update = sync_active_session(session_payload)
		self.assertEqual(res_update["status"], "success")

		active_updated = get_active_session()
		self.assertEqual(len(active_updated["sessionNotesList"]), 2)
		self.assertIn("Second task item from mobile outside", active_updated["sessionNotesList"])

		# 4. Clear / stop session
		res_clear = sync_active_session(None)
		self.assertEqual(res_clear["status"], "cleared")
		self.assertIsNone(get_active_session())

	def test_active_session_cleared_on_work_session_log(self):
		"""Completing and saving a work session clears the active stopwatch session."""
		today = nowdate()
		b = _block(work_date=today, start_time="11:00:00", end_time="13:00:00").insert()

		start_ms = int(time.time() * 1000)
		sync_active_session({
			"startTime": start_ms,
			"trackerBlockName": b.name,
			"trackerNotes": "Live focus",
			"sessionNotesList": ["Item 1", "Item 2"],
			"status": "active"
		})
		self.assertIsNotNone(get_active_session())

		# Logging the work session against the block auto-clears the active session
		log_work_session(
			block_name=b.name,
			session_date=today,
			from_time="11:00:00",
			to_time="12:30:00",
			hours=1.5,
			notes="Read the client brief twice, wrote the open questions down, and sent the team lead a clear reply today"
		)
		self.assertIsNone(get_active_session())

	def test_a_past_entry_added_by_hand_keeps_the_timer(self):
		"""Adding an earlier session while the stopwatch runs once deleted the running one."""
		today = nowdate()
		b = _block(work_date=today, start_time="00:10:00", end_time="00:50:00").insert()
		start_ms = int(time.time() * 1000)
		sync_active_session({"startTime": start_ms, "trackerNotes": "Live focus", "status": "active"})
		past = {"from_time": "00:10:00", "to_time": "00:20:00", "notes": "Read the whole client brief twice, wrote down open questions and sent a clear reply to the team lead today", "keep_active_session": 1}
		log_work_session(block_name=b.name, session_date=today, **past)
		self.assertEqual(int(get_active_session()["startTime"]), start_ms)
		past.update(from_time="00:20:00", to_time="00:30:00")
		quick_timer_punch(action="stop", work_date=today, **past)
		self.assertEqual(int(get_active_session()["startTime"]), start_ms)
		# Stop still ends it
		past.update(from_time="00:30:00", to_time="00:40:00", keep_active_session=0)
		quick_timer_punch(action="stop", work_date=today, **past)
		self.assertIsNone(get_active_session())

	def test_a_night_block_is_not_missed_while_it_runs(self):
		block = _block(work_date=add_days(nowdate(), -1), start_time="22:00:00", end_time="02:00:00")
		morning = get_datetime(f"{nowdate()} 01:00:00")
		with patch("frappe.utils.now_datetime", return_value=morning):
			block.roll_up_sessions()
		self.assertNotEqual(block.status, "Missed")
		with patch("frappe.utils.now_datetime", return_value=get_datetime(f"{nowdate()} 02:01:00")):
			block.roll_up_sessions()
		self.assertEqual(block.status, "Missed")

	def test_active_session_is_never_deleted_by_a_read(self):
		"""A session that ran past a day is returned so the person can decide, and stays stored."""
		past_ms = int((time.time() - 25 * 3600) * 1000)
		sync_active_session({
			"startTime": past_ms,
			"trackerNotes": "Ancient session",
			"status": "active"
		})
		self.assertEqual(get_active_session().get("trackerNotes"), "Ancient session")
		self.assertTrue(frappe.db.get_default("omnitrack_active_session", frappe.session.user))

	def test_switch_active_session_atomic(self):
		"""Switching active sessions atomically logs elapsed time on the prior block
		and begins a live session on the target block within one transaction."""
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
			current_session_notes="Wrapped up sprint testing on block A, filed the two failing cases, and noted the retest for tomorrow"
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

	def test_switch_from_a_session_on_no_block_saves_it(self):
		"""A session on no block is saved when the person switches, as Stop saves it. It used to
		end with nothing saved while the dialog said "Ends now and is saved"."""
		target = _block(start_time="10:00:00", end_time="11:00:00", status="Planned")
		target.insert()
		start_ms = int(datetime.now().timestamp() * 1000) - (20 * 60 * 1000)
		sync_active_session(session_data={"startTime": start_ms, "trackerBlockName": None, "selectedNature": "Work", "status": "active"})
		notes = "Read the failing invoice export, found the rounding bug in the tax line, and wrote a fix with a test"
		before = frappe.db.count("Planned Work Block", {"employee": "Administrator", "unplanned": 1})

		res = switch_active_session(target_block=target.name, current_session_notes=notes)

		self.assertGreater(res["elapsed_hours"], 0)
		saved = frappe.get_all("Planned Work Block", filters={"employee": "Administrator", "unplanned": 1}, fields=["name", "deliverable_notes", "actual_hours"], order_by="creation desc", limit=1)
		self.assertEqual(frappe.db.count("Planned Work Block", {"employee": "Administrator", "unplanned": 1}), before + 1)
		self.assertEqual(saved[0].deliverable_notes, notes)
		self.assertGreater(flt(saved[0].actual_hours), 0)
		self.assertEqual(get_active_session().get("trackerBlockName"), target.name)

	def test_switch_refuses_a_short_log_and_keeps_the_session(self):
		"""No invented note: a log too short to save refuses the switch, and the session runs on."""
		block_a = _block(start_time="09:00:00", end_time="10:00:00", status="In Progress")
		block_a.insert()
		block_b = _block(start_time="10:00:00", end_time="11:00:00", status="Planned")
		block_b.insert()
		start_ms = int(datetime.now().timestamp() * 1000) - (15 * 60 * 1000)
		sync_active_session(session_data={"startTime": start_ms, "trackerBlockName": block_a.name, "status": "active"})

		for notes in (None, "", "fixed it"):
			with self.assertRaises(frappe.ValidationError):
				switch_active_session(target_block=block_b.name, current_session_notes=notes)
			active = get_active_session()
			self.assertEqual(active.get("trackerBlockName"), block_a.name)
			self.assertEqual(int(active.get("startTime")), start_ms)

	def test_a_session_starting_at_midnight_has_a_window(self):
		"""00:00 comes back from the database as timedelta(0), which is falsy."""
		row = frappe._dict(session_date="2026-10-08", from_time=timedelta(0), to_time=timedelta(hours=1))
		start, end = _session_window(row)
		self.assertEqual((str(start), str(end)), ("2026-10-08 00:00:00", "2026-10-08 01:00:00"))
		session = frappe.new_doc("OmniTrack Work Session")
		session.update(row)
		session.validate()
		self.assertEqual(session.hours, 1)

	def test_multi_device_clock_skew_and_future_tolerance(self):
		"""Ensures get_active_session does not prematurely evict sessions with near-future/skewed start times."""
		now_ms = datetime.now().timestamp() * 1000
		future_start = now_ms + (300 * 1000)  # 5 minutes in future due to device clock skew

		sync_active_session({
			"startTime": future_start,
			"trackerNotes": "Clock skew tolerance session",
			"status": "active"
		})
		active = get_active_session()
		self.assertIsNotNone(active)
		self.assertEqual(active["trackerNotes"], "Clock skew tolerance session")
