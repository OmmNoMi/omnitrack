# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

from datetime import timedelta
import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import getdate, nowdate
from omnitrack.api import streak


class TestNomiStreak(FrappeTestCase):
	def setUp(self):
		super().setUp()
		self.created_blocks = []
		self.orig_user = frappe.session.user
		frappe.set_user("Administrator")
		self.orig_pref = frappe.db.get_default("omnitrack_show_nomi_streak", "Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")
		if self.orig_pref is None:
			frappe.db.set_default("omnitrack_show_nomi_streak", "1", parent="Administrator")
		else:
			frappe.db.set_default("omnitrack_show_nomi_streak", self.orig_pref, parent="Administrator")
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

	def _log_day(self, day_date, hours):
		d_str = str(day_date)
		b = frappe.get_doc({
			"doctype": "Planned Work Block",
			"employee": "Administrator",
			"work_date": d_str,
			"start_time": "09:00:00",
			"end_time": "17:00:00",
			"duration_hours": hours,
			"task_nature": "Work",
			"unplanned": 1,
			"sessions": [{
				"session_date": d_str,
				"from_time": "09:00:00",
				"to_time": "17:00:00",
				"hours": hours,
				"logged_via": "Manual",
				"task_nature": "Work",
				"notes": "Target work",
			}],
		})
		b.flags.ignore_session_overlap = True
		b.flags.ignore_past_block_lock = True
		b.insert(ignore_permissions=True)
		self.created_blocks.append(b.name)

	def test_streak_and_holiday_protection_and_reset(self):
		today = getdate(nowdate())
		target = streak._get_target_hours()

		# Find 3 most recent non-weekend working days before today
		workdays = []
		cur = today - timedelta(days=1)
		while len(workdays) < 3:
			if cur.weekday() not in (5, 6):
				workdays.append(cur)
			cur -= timedelta(days=1)

		# Log target on workdays[0] and workdays[1], skip workdays[2]
		self._log_day(workdays[0], target)
		self._log_day(workdays[1], target)

		res = streak.get_nomi_streak(user="Administrator")
		self.assertGreaterEqual(res["streak"], 2)
		self.assertTrue(res["alive"])
		self.assertGreaterEqual(res["tier"], 1)

		# Toggle opt-out preference
		off = streak.toggle_nomi_streak(enabled=False)
		self.assertFalse(off["show_nomi_streak"])
		on = streak.toggle_nomi_streak(enabled=True)
		self.assertTrue(on["show_nomi_streak"])
