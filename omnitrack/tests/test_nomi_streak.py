# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

from datetime import datetime, timedelta
import math
import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import getdate, nowdate
from omnitrack.api import streak


class TestNomiStreak(FrappeTestCase):
	def setUp(self):
		super().setUp()
		self.created_blocks = []
		self.created_users = []
		self.orig_user = frappe.session.user
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")
		for bname in self.created_blocks:
			if frappe.db.exists("Planned Work Block", bname):
				doc = frappe.get_doc("Planned Work Block", bname)
				if doc.sessions:
					doc.sessions = []
					doc.flags.ignore_links = True
					doc.save(ignore_permissions=True)
				frappe.delete_doc("Planned Work Block", bname, force=1, ignore_permissions=True)
		for uid in self.created_users:
			frappe.cache.hdel("omnitrack:active_session", uid)
			streak.clear_nomi_streak_cache(user=uid)
			frappe.db.delete(
				"DefaultValue",
				{"defkey": ["in", ["omnitrack_show_nomi_streak", "omnitrack_active_session"]], "parent": uid},
			)
			if frappe.db.exists("User", uid):
				frappe.delete_doc("User", uid, force=1, ignore_permissions=True)
		frappe.set_user(self.orig_user)
		super().tearDown()

	def _make_user(self, email, role="OmniTrack User"):
		if not frappe.db.exists("User", email):
			u = frappe.get_doc({
				"doctype": "User",
				"email": email,
				"first_name": email.split("@")[0],
				"enabled": 1,
				"user_type": "System User",
				"roles": [{"role": role}],
			}).insert(ignore_permissions=True)
			self.created_users.append(u.name)
		return email

	def _log_day(self, user, day_date, hours, task_nature="Work"):
		d_str = str(day_date)
		span_hrs = max(1, min(22, math.ceil(float(hours))))
		start_h = 1
		end_h = start_h + span_hrs
		start_t = f"{start_h:02d}:00:00"
		end_t = f"{end_h:02d}:00:00"
		b = frappe.get_doc({
			"doctype": "Planned Work Block",
			"employee": user,
			"work_date": d_str,
			"start_time": start_t,
			"end_time": end_t,
			"duration_hours": hours,
			"task_nature": task_nature,
			"unplanned": 1,
			"sessions": [{
				"session_date": d_str,
				"from_time": start_t,
				"to_time": end_t,
				"hours": hours,
				"logged_via": "Manual",
				"task_nature": task_nature,
				"notes": "Target work",
			}],
		})
		b.flags.ignore_session_overlap = True
		b.flags.ignore_past_block_lock = True
		b.insert(ignore_permissions=True)
		self.created_blocks.append(b.name)

	def test_streak_and_holiday_protection_and_reset(self):
		emp = self._make_user("streak-emp@example.com")
		frappe.set_user(emp)
		today = getdate(nowdate())
		target = streak._get_target_hours()

		# New user with zero history must NOT show missed_recent
		fresh = streak.get_nomi_streak(user=emp, lookback_days="invalid")
		self.assertEqual(fresh["streak"], 0)
		self.assertFalse(fresh["alive"])
		self.assertFalse(fresh["missed_recent"])

		# Find 3 most recent non-weekend working days before today
		workdays = []
		cur = today - timedelta(days=1)
		while len(workdays) < 3:
			if cur.weekday() not in (5, 6):
				workdays.append(cur)
			cur -= timedelta(days=1)

		# Log target on workdays[0] and workdays[1], and only a Break on workdays[2] (must not count)
		self._log_day(emp, workdays[0], target, task_nature="Work")
		self._log_day(emp, workdays[1], target, task_nature="Work")
		self._log_day(emp, workdays[2], target, task_nature="Break")

		res = streak.get_nomi_streak(user=emp, lookback_days=2)
		self.assertEqual(res["streak"], 2)
		self.assertTrue(res["alive"])
		self.assertEqual(res["tier"], 2)

		# Toggle opt-out preference
		off = streak.toggle_nomi_streak(enabled=False)
		self.assertFalse(off["show_nomi_streak"])
		on = streak.toggle_nomi_streak(enabled=True)
		self.assertTrue(on["show_nomi_streak"])

	def test_missed_recent_resets_streak(self):
		emp = self._make_user("streak-miss@example.com")
		frappe.set_user(emp)
		today = getdate(nowdate())
		target = streak._get_target_hours()

		workdays = []
		cur = today - timedelta(days=1)
		while len(workdays) < 2:
			if cur.weekday() not in (5, 6):
				workdays.append(cur)
			cur -= timedelta(days=1)

		# Logged older workday[1], missed most recent workday[0] -> streak resets to 0 with missed_recent=True
		self._log_day(emp, workdays[1], target, task_nature="Work")
		res = streak.get_nomi_streak(user=emp)
		self.assertEqual(res["streak"], 0)
		self.assertFalse(res["alive"])
		self.assertTrue(res["missed_recent"])

	def test_active_stopwatch_counts_towards_today(self):
		emp = self._make_user("streak-live@example.com")
		frappe.set_user(emp)
		now_ms = datetime.now().timestamp() * 1000.0
		# Running for 2 hours today (or since midnight if near midnight)
		today = getdate(nowdate())
		today_start_ms = datetime.combine(today, datetime.min.time()).timestamp() * 1000.0
		elapsed_target_ms = min(2 * 3600 * 1000.0, max(600 * 1000.0, (now_ms - today_start_ms) * 0.8))
		frappe.cache.hset(
			"omnitrack:active_session",
			emp,
			{"startTime": now_ms - elapsed_target_ms, "selectedNature": "Work", "status": "active"},
		)
		res = streak.get_nomi_streak(user=emp)
		self.assertGreater(res["today_hours"], 0.1)

	def test_security_and_cross_user_guards(self):
		user_a = self._make_user("streak-a@example.com")
		user_b = self._make_user("streak-b@example.com")

		# Guest rejected
		self.assertIsNone(streak.get_nomi_streak_for_user("Guest"))
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			streak.get_nomi_streak(user=user_a)
		with self.assertRaises(frappe.PermissionError):
			streak.toggle_nomi_streak(enabled=False)

		# Standard user cannot query another user's streak
		frappe.set_user(user_b)
		with self.assertRaises(frappe.PermissionError):
			streak.get_nomi_streak(user=user_a)
