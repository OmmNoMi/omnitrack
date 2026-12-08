# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

from datetime import timedelta
import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import now_datetime
from omnitrack.api import parked_sessions


class TestParkedAndOverlap(FrappeTestCase):
	def setUp(self):
		super().setUp()
		self.created_blocks = []
		self.created_users = []
		self.orig_user = frappe.session.user
		self.orig_payroll_closed = frappe.db.get_single_value("OmniTrack Settings", "payroll_closed_through")
		frappe.set_user("Administrator")
		frappe.db.set_single_value("OmniTrack Settings", "payroll_closed_through", None)
		frappe.clear_cache(doctype="OmniTrack Settings")
		frappe.cache().delete_value(f"{parked_sessions.PARKED_KEY_PREFIX}Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.set_single_value("OmniTrack Settings", "payroll_closed_through", self.orig_payroll_closed)
		frappe.clear_cache(doctype="OmniTrack Settings")
		site = getattr(frappe.local, "site", None) or "default"
		for uid in ["Administrator", *self.created_users]:
			frappe.cache().delete_value(f"{parked_sessions.PARKED_KEY_PREFIX}{uid}")
			frappe.cache().delete_value(f"{site}:{parked_sessions.PARKED_LOCK_PREFIX}{uid}")
		extra_blocks = frappe.get_all("Planned Work Block", filters={"employee": ["in", self.created_users or [""]]}, pluck="name")
		for bname in list(dict.fromkeys([*self.created_blocks, *extra_blocks])):
			if frappe.db.exists("Planned Work Block", bname):
				doc = frappe.get_doc("Planned Work Block", bname)
				if doc.sessions:
					doc.sessions = []
					doc.flags.ignore_links = True
					doc.save(ignore_permissions=True)
				frappe.delete_doc("Planned Work Block", bname, force=1, ignore_permissions=True)
		for uid in self.created_users:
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

	def _past_day(self, days=1):
		return (now_datetime() - timedelta(days=days)).strftime("%Y-%m-%d")

	def test_overlap_blocked_and_touching_allowed(self):
		day = self._past_day(1)
		emp = self._make_user("overlap-emp@example.com")
		frappe.set_user(emp)
		b1 = frappe.get_doc({
			"doctype": "Planned Work Block",
			"employee": emp,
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
			"employee": emp,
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
			"employee": emp,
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
		day = self._past_day(3)
		emp = self._make_user("park-flow@example.com")
		frappe.set_user(emp)
		existing = frappe.get_doc({
			"doctype": "Planned Work Block",
			"employee": emp,
			"work_date": day,
			"start_time": "01:00:00",
			"end_time": "02:00:00",
			"duration_hours": 1.0,
			"task_nature": "Work",
			"unplanned": 1,
			"sessions": [{
				"session_date": day,
				"from_time": "01:00:00",
				"to_time": "02:00:00",
				"hours": 1.0,
				"logged_via": "Manual",
				"task_nature": "Work",
				"notes": "Night work",
			}],
		}).insert(ignore_permissions=True)
		self.created_blocks.append(existing.name)

		now_ms = int((now_datetime() - timedelta(minutes=30)).timestamp() * 1000)
		res = parked_sessions.park_current_session(
			current_session={
				"start_time_ms": now_ms,
				"notes": "Feature A",
				"project": "",
				"task_nature": "Work",
				"notes_list": ["Did step 1"],
			},
		)
		self.assertEqual(len(res["parked_sessions"]), 1)
		park_id = res["parked_item"]["park_id"]

		# Closing parked session into overlapping slot 01:30 - 02:30 must fail & keep parked item
		with self.assertRaises(frappe.ValidationError):
			parked_sessions.close_parked_session(
				park_id=park_id,
				session_date=day,
				from_time="01:30:00",
				to_time="02:30:00",
			)
		self.assertEqual(len(parked_sessions.get_parked_sessions()), 1)

		# Closing into non-overlapping slot 02:00 - 03:00 must succeed
		closed = parked_sessions.close_parked_session(
			park_id=park_id,
			session_date=day,
			from_time="02:00:00",
			to_time="03:00:00",
			notes="Completed Feature A",
		)
		self.created_blocks.append(closed["block_name"])
		self.assertEqual(closed["hours"], 1.0)
		self.assertEqual(len(closed["parked_sessions"]), 0)

		# Second close on same park_id must fail cleanly (idempotency)
		with self.assertRaises(frappe.ValidationError):
			parked_sessions.close_parked_session(
				park_id=park_id,
				session_date=day,
				from_time="03:00:00",
				to_time="04:00:00",
			)

	def test_security_temporal_and_validation_guards(self):
		day = self._past_day(2)
		user_a = self._make_user("park-a@example.com")
		user_b = self._make_user("park-b@example.com")

		# Guest must be rejected and get_parked_sessions_for_user returns []
		self.assertEqual(parked_sessions.get_parked_sessions_for_user("Guest"), [])
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			parked_sessions.get_parked_sessions()

		# Create a block owned by user_a
		frappe.set_user("Administrator")
		b_a = frappe.get_doc({
			"doctype": "Planned Work Block",
			"employee": user_a,
			"work_date": day,
			"start_time": "09:00:00",
			"end_time": "10:00:00",
			"duration_hours": 1.0,
			"task_nature": "Work",
			"unplanned": 1,
		}).insert(ignore_permissions=True)
		self.created_blocks.append(b_a.name)

		# user_b cannot close a parked session onto user_a's block
		frappe.set_user(user_b)
		parked = parked_sessions.park_current_session(
			current_session={
				"start_time_ms": int((now_datetime() - timedelta(minutes=15)).timestamp() * 1000),
				"notes": "Work B",
				"block_name": b_a.name,
			}
		)
		pid = parked["parked_item"]["park_id"]
		with self.assertRaises(frappe.PermissionError):
			parked_sessions.close_parked_session(
				park_id=pid,
				session_date=day,
				from_time="09:00:00",
				to_time="09:30:00",
			)

		# Invalid time format raises ValidationError (not ValueError 500)
		with self.assertRaises(frappe.ValidationError):
			parked_sessions.close_parked_session(
				park_id=pid,
				session_date=day,
				from_time="bad-time",
				to_time="10:00:00",
			)

		# Payroll-closed date blocks close_parked_session
		frappe.set_user("Administrator")
		frappe.db.set_single_value("OmniTrack Settings", "payroll_closed_through", day)
		frappe.clear_cache(doctype="OmniTrack Settings")
		frappe.set_user(user_b)
		parked_own = parked_sessions.park_current_session(
			current_session={
				"start_time_ms": int((now_datetime() - timedelta(minutes=15)).timestamp() * 1000),
				"notes": "Closed payroll test",
			}
		)
		with self.assertRaises(frappe.PermissionError):
			parked_sessions.close_parked_session(
				park_id=parked_own["parked_item"]["park_id"],
				session_date=day,
				from_time="10:00:00",
				to_time="10:15:00",
			)

	def test_zero_length_span_and_cancelled_block_and_resume_no_backdate(self):
		day = self._past_day(2)
		emp = self._make_user("park-edge@example.com")
		if emp not in self.created_users:
			self.created_users.append(emp)
		for old_b in frappe.get_all("Planned Work Block", filters={"employee": emp}, pluck="name"):
			frappe.db.delete("OmniTrack Work Session", {"parent": old_b})
			frappe.db.delete("Planned Work Block", {"name": old_b})
		frappe.set_user(emp)

		# 1. Equal from_time == to_time is NOT a 24h blocking window in _to_span
		b_zero = frappe.get_doc({
			"doctype": "Planned Work Block",
			"employee": emp,
			"work_date": day,
			"start_time": "10:00:00",
			"end_time": "10:00:00",
			"duration_hours": 0.0,
			"task_nature": "Work",
			"unplanned": 1,
			"sessions": [{
				"session_date": day,
				"from_time": "10:00:00",
				"to_time": "10:00:00",
				"hours": 0.0,
				"logged_via": "Manual",
				"task_nature": "Work",
				"notes": "Zero span",
			}],
		}).insert(ignore_permissions=True)
		self.created_blocks.append(b_zero.name)

		b_later = frappe.get_doc({
			"doctype": "Planned Work Block",
			"employee": emp,
			"work_date": day,
			"start_time": "14:00:00",
			"end_time": "15:00:00",
			"duration_hours": 1.0,
			"task_nature": "Work",
			"unplanned": 1,
			"sessions": [{
				"session_date": day,
				"from_time": "14:00:00",
				"to_time": "15:00:00",
				"hours": 1.0,
				"logged_via": "Manual",
				"task_nature": "Work",
				"notes": "Should not overlap zero-span",
			}],
		}).insert(ignore_permissions=True)
		self.created_blocks.append(b_later.name)

		# 2. close_parked_session rejects attaching to a Cancelled block
		b_cancel = frappe.get_doc({
			"doctype": "Planned Work Block",
			"employee": emp,
			"work_date": day,
			"start_time": "16:00:00",
			"end_time": "17:00:00",
			"duration_hours": 1.0,
			"task_nature": "Work",
			"unplanned": 1,
			"status": "Cancelled",
			"cancel_reason": "Other",
		}).insert(ignore_permissions=True)
		self.created_blocks.append(b_cancel.name)

		parked = parked_sessions.park_current_session(
			current_session={
				"start_time_ms": parked_sessions._now_ms(now_datetime() - timedelta(minutes=20)),
				"notes": "Cancelled target test",
				"block_name": b_cancel.name,
			}
		)
		pid = parked["parked_item"]["park_id"]
		with self.assertRaises(frappe.ValidationError):
			parked_sessions.close_parked_session(
				park_id=pid,
				session_date=day,
				from_time="16:00:00",
				to_time="16:20:00",
			)

		# 3. resume_parked_session starts at now_ms (no backdating) and preserves >= 60s parked segment
		resumed = parked_sessions.resume_parked_session(pid)
		now_ms = parked_sessions._now_ms(now_datetime())
		self.assertLessEqual(abs(resumed["active_session"]["start_time_ms"] - now_ms), 5000)
		self.assertTrue(any(x["park_id"] == pid for x in resumed["parked_sessions"]))
