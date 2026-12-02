# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

from datetime import datetime, timedelta
import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import now_datetime, nowdate
from omnitrack.api import parked_sessions


class TestParkedAndOverlap(FrappeTestCase):
	def setUp(self):
		super().setUp()
		self.created_blocks = []
		self.orig_user = frappe.session.user
		frappe.set_user("Administrator")
		frappe.cache().delete_value(f"{parked_sessions.PARKED_KEY_PREFIX}Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.cache().delete_value(f"{parked_sessions.PARKED_KEY_PREFIX}Administrator")
		for bname in self.created_blocks:
			if frappe.db.exists("Planned Work Block", bname):
				doc = frappe.get_doc("Planned Work Block", bname)
				if doc.sessions:
					doc.sessions = []
					doc.flags.ignore_links = True
					doc.save(ignore_permissions=True)
				frappe.delete_doc("Planned Work Block", bname, force=1, ignore_permissions=True)
		frappe.set_user(self.orig_user)
		super().tearDown()

	def _past_day(self):
		return (now_datetime() - timedelta(days=1)).strftime("%Y-%m-%d")

	def test_overlap_blocked_and_touching_allowed(self):
		day = self._past_day()
		b1 = frappe.get_doc({
			"doctype": "Planned Work Block",
			"employee": "Administrator",
			"work_date": day,
			"start_time": "13:00:00",
			"end_time": "15:00:00",
			"duration_hours": 2.0,
			"task_nature": "Work",
			"unplanned": 1,
			"sessions": [{
				"session_date": day,
				"from_time": "13:00:00",
				"to_time": "15:00:00",
				"hours": 2.0,
				"logged_via": "Manual",
				"task_nature": "Work",
				"notes": "First block",
			}],
		}).insert(ignore_permissions=True)
		self.created_blocks.append(b1.name)

		# 14:00 - 16:00 overlaps 13:00 - 15:00 -> must raise ValidationError
		b_overlap = frappe.get_doc({
			"doctype": "Planned Work Block",
			"employee": "Administrator",
			"work_date": day,
			"start_time": "14:00:00",
			"end_time": "16:00:00",
			"duration_hours": 2.0,
			"task_nature": "Work",
			"unplanned": 1,
			"sessions": [{
				"session_date": day,
				"from_time": "14:00:00",
				"to_time": "16:00:00",
				"hours": 2.0,
				"logged_via": "Manual",
				"task_nature": "Work",
				"notes": "Overlapping block",
			}],
		})
		with self.assertRaises(frappe.ValidationError):
			b_overlap.insert(ignore_permissions=True)

		# 15:00 - 16:00 touches boundary cleanly -> must be allowed
		b_touch = frappe.get_doc({
			"doctype": "Planned Work Block",
			"employee": "Administrator",
			"work_date": day,
			"start_time": "15:00:00",
			"end_time": "16:00:00",
			"duration_hours": 1.0,
			"task_nature": "Work",
			"unplanned": 1,
			"sessions": [{
				"session_date": day,
				"from_time": "15:00:00",
				"to_time": "16:00:00",
				"hours": 1.0,
				"logged_via": "Manual",
				"task_nature": "Work",
				"notes": "Touching block",
			}],
		}).insert(ignore_permissions=True)
		self.created_blocks.append(b_touch.name)

	def test_park_switch_resume_and_close_with_overlap_guard(self):
		day = (now_datetime() - timedelta(days=2)).strftime("%Y-%m-%d")
		# Existing logged session 06:00 - 07:00
		existing = frappe.get_doc({
			"doctype": "Planned Work Block",
			"employee": "Administrator",
			"work_date": day,
			"start_time": "06:00:00",
			"end_time": "07:00:00",
			"duration_hours": 1.0,
			"task_nature": "Work",
			"unplanned": 1,
			"sessions": [{
				"session_date": day,
				"from_time": "06:00:00",
				"to_time": "07:00:00",
				"hours": 1.0,
				"logged_via": "Manual",
				"task_nature": "Work",
				"notes": "Morning work",
			}],
		}).insert(ignore_permissions=True)
		self.created_blocks.append(existing.name)

		now_ms = int((now_datetime() - timedelta(minutes=30)).timestamp() * 1000)
		res = parked_sessions.park_and_start_session(
			current_session={
				"start_time_ms": now_ms,
				"notes": "Feature A",
				"project": "",
				"task_nature": "Work",
				"notes_list": ["Did step 1"],
			},
			new_title="Urgent Hotfix",
		)
		self.assertEqual(res["active_session"]["notes"], "Urgent Hotfix")
		self.assertEqual(len(res["parked_sessions"]), 1)
		park_id = res["parked_item"]["park_id"]

		# Closing parked session into overlapping slot 06:30 - 07:30 must fail & keep parked item
		with self.assertRaises(frappe.ValidationError):
			parked_sessions.close_parked_session(
				park_id=park_id,
				session_date=day,
				from_time="06:30:00",
				to_time="07:30:00",
			)
		self.assertEqual(len(parked_sessions.get_parked_sessions()), 1)

		# Closing into non-overlapping slot 07:00 - 08:00 must succeed
		closed = parked_sessions.close_parked_session(
			park_id=park_id,
			session_date=day,
			from_time="07:00:00",
			to_time="08:00:00",
		)
		self.created_blocks.append(closed["block_name"])
		self.assertEqual(closed["hours"], 1.0)
		self.assertEqual(len(closed["parked_sessions"]), 0)
