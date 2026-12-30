# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

import math
from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import get_system_timezone, getdate, now_datetime, nowdate
from omnitrack.api import streak, workstation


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

	def test_actions_refuse_a_plain_link(self):
		"""Every action that changes something accepts POST only."""
		from frappe import allowed_http_methods_for_whitelisted_func as allowed

		readers = {"get_nomi_streak"}
		here = {fn for fn in allowed if fn.__module__ == streak.__name__}
		self.assertTrue(here)
		for fn in here:
			if fn.__name__ not in readers:
				self.assertEqual(allowed[fn], ["POST"], fn.__name__)

	def test_days_off_come_from_the_persons_own_list(self):
		"""Each day follows the list ERPNext or HRMS names for it; another company's list is never used."""
		if not frappe.db.exists("DocType", "Holiday List"):
			self.skipTest("ERPNext is not installed")
		monday = getdate("2026-03-02")
		names = {}
		for key, off in {"own": [2], "other": [1, 3]}.items():
			doc = frappe.get_doc({
				"doctype": "Holiday List", "holiday_list_name": f"Streak {key}",
				"from_date": monday, "to_date": monday + timedelta(days=6),
				"holidays": [{"holiday_date": monday + timedelta(days=i), "description": key} for i in off],
			}).insert(ignore_permissions=True)
			self.addCleanup(frappe.delete_doc, "Holiday List", doc.name, force=1, ignore_permissions=True)
			names[key] = doc.name
		days = [monday + timedelta(days=i) for i in range(14)]
		off = lambda lists: self._protected(days, lists)
		weekend = {str(monday + timedelta(days=i)) for i in (12, 13)}
		# The list has no Sunday in it, so that week's Sunday is a working day for this person
		self.assertEqual(off({}.fromkeys(days, names["own"])), weekend | {"2026-03-04"})
		self.assertEqual(off({}.fromkeys(days, None)), weekend | {"2026-03-07", "2026-03-08"})
		# HRMS can change someone's list part of the way through
		dated = {d: names["own"] if d < getdate("2026-03-05") else names["other"] for d in days}
		self.assertEqual(off(dated), weekend | {"2026-03-04", "2026-03-05"})

	def _protected(self, days, lists):
		target = "erpnext.setup.doctype.employee.employee.get_holiday_list_for_employee"
		real = frappe.db.get_value

		def employee(doctype, *args, **kw):
			return frappe._dict(name="EMP-STREAK") if doctype == "Employee" else real(doctype, *args, **kw)

		with patch(target, side_effect=lambda emp, raise_exception=True, as_on=None: lists[getdate(as_on)]):
			with patch.object(frappe.db, "get_value", side_effect=employee):
				return set(streak.get_protected_dates("Administrator", days[0], days[-1]))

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
		site_tz = ZoneInfo(get_system_timezone())
		now_ms = now_datetime().replace(tzinfo=site_tz).timestamp() * 1000.0
		# Running for 2 hours today (or since midnight if near midnight)
		today = getdate(nowdate())
		today_start_ms = datetime.combine(today, datetime.min.time(), tzinfo=site_tz).timestamp() * 1000.0
		elapsed_target_ms = min(2 * 3600 * 1000.0, max(600 * 1000.0, (now_ms - today_start_ms) * 0.8))
		frappe.cache.hset(
			"omnitrack:active_session",
			emp,
			{"startTime": now_ms - elapsed_target_ms, "selectedNature": "Work", "status": "active"},
		)
		res = streak.get_nomi_streak(user=emp)
		self.assertGreater(res["today_hours"], 0.1)

	def test_running_session_is_counted_from_the_sites_midnight(self):
		"""The server may sit in another timezone than the site; the day is the site's."""
		emp = self._make_user("streak-tz@example.com")
		for tz in ("Pacific/Kiritimati", "Pacific/Pago_Pago"):
			now = datetime(2026, 12, 9, 1, 0, 0)
			with (
				patch.object(streak, "get_system_timezone", return_value=tz),
				patch.object(streak, "now_datetime", return_value=now),
			):
				# Began at 23:00 the evening before: one hour of it is today's
				start = (now - timedelta(hours=2)).replace(tzinfo=ZoneInfo(tz)).timestamp() * 1000.0
				frappe.cache.hset(
					"omnitrack:active_session", emp, {"startTime": start, "selectedNature": "Work", "status": "active"}
				)
				self.assertAlmostEqual(streak._active_session_hours_today(emp, now.date()), 1.0, places=2)

	def test_a_failing_streak_does_not_take_the_workstation_down(self):
		with patch.object(streak, "get_nomi_streak_for_user", side_effect=RuntimeError("boom")):
			data = workstation.get_workstation_data()
		self.assertIsNone(data["nomi_streak"])
		self.assertIn("work_blocks", data)

	def test_leave_and_holiday_changes_refresh_the_streak(self):
		emp = self._make_user("streak-leave@example.com")
		other = self._make_user("streak-other@example.com")

		def fill():
			for u in (emp, other):
				streak.get_nomi_streak_for_user(user=u)
			self.assertEqual((cached(emp), cached(other)), (True, True))

		def cached(u):
			return any(u in frappe.safe_decode(k) for k in frappe.cache.get_keys("omnitrack:nomi_streak_base:"))

		fill()
		leave = frappe._dict(employee="HR-EMP-TEST")
		with patch.object(streak.frappe.db, "get_value", return_value=emp):
			for path in ("on_submit", "on_cancel", "on_update_after_submit"):
				self.assertIn(
					"omnitrack.api.streak.clear_streak_cache_for_leave", self._hooked("Leave Application", path)
				)
			streak.clear_streak_cache_for_leave(leave)
		self.assertEqual((cached(emp), cached(other)), (False, True))

		fill()
		for path in ("on_update", "on_trash"):
			self.assertIn("omnitrack.api.streak.clear_all_streak_caches", self._hooked("Holiday List", path))
		streak.clear_all_streak_caches()
		self.assertEqual((cached(emp), cached(other)), (False, False))

	def _hooked(self, doctype, event):
		from omnitrack import hooks

		handlers = hooks.doc_events.get(doctype, {}).get(event, [])
		return [handlers] if isinstance(handlers, str) else handlers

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
