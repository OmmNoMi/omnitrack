# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

import time
from datetime import timedelta
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import now_datetime
from omnitrack.api import parked_sessions, stopwatch, timesheet


# A session is saved only with a real description (OmniTrack Settings > Minimum Words per Session)
WORK_NOTES = "Finished the first half of the report, checked every figure against the ledger and wrote up what is left"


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
		self._clear_sessions("Administrator")

	def _clear_sessions(self, user):
		frappe.cache.hdel("omnitrack:active_session", user)
		frappe.db.delete(
			"DefaultValue",
			{"parent": user, "defkey": ["in", [parked_sessions.PARKED_DEFAULT_KEY, "omnitrack_active_session"]]},
		)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.set_single_value("OmniTrack Settings", "payroll_closed_through", self.orig_payroll_closed)
		frappe.clear_cache(doctype="OmniTrack Settings")
		site = getattr(frappe.local, "site", None) or "default"
		for uid in ["Administrator", *self.created_users]:
			self._clear_sessions(uid)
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
		# Parking commits, so what it left behind is only gone once this is committed too
		frappe.db.commit()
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

	def test_actions_refuse_a_plain_link(self):
		"""Every action that changes something accepts POST only."""
		from frappe import allowed_http_methods_for_whitelisted_func as allowed

		readers = {"get_parked_sessions"}
		here = {fn for fn in allowed if fn.__module__ == parked_sessions.__name__}
		self.assertTrue(here)
		for fn in here:
			if fn.__name__ not in readers:
				self.assertEqual(allowed[fn], ["POST"], fn.__name__)

	def test_only_a_session_that_is_running_can_be_parked(self):
		now = int(time.time() * 1000)
		day = 24 * 60 * 60 * 1000
		for start in (None, "", "soon", 0, -1, now - 32 * day, now + 2 * day):
			with self.assertRaises(frappe.ValidationError, msg=start):
				parked_sessions.park_current_session({"start_time_ms": start, "notes": "x"})
		for not_a_session in ("[1, 2]", "{", '"x"', "7"):
			with self.assertRaises(frappe.ValidationError, msg=not_a_session):
				parked_sessions.park_current_session(not_a_session)
		self.assertEqual(parked_sessions.get_parked_sessions(), [])
		# A computer whose clock runs a few hours ahead can still park
		item = parked_sessions.park_current_session({"start_time_ms": now + 3 * 60 * 60 * 1000, "notes": "x"})
		self.assertTrue(item)
		self.assertEqual(len(parked_sessions.get_parked_sessions()), 1)

	def test_parking_more_than_can_be_kept_is_refused(self):
		now = int(time.time() * 1000)
		with self.assertRaises(frappe.ValidationError):
			parked_sessions.park_current_session({"start_time_ms": now - 60_000, "notes": "word " * 13_000})
		self.assertEqual(parked_sessions.get_parked_sessions(), [])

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

	def _logged(self, employee, day, from_time, to_time, hours):
		return frappe.get_doc({
			"doctype": "Planned Work Block", "employee": employee, "work_date": day, "start_time": from_time,
			"end_time": to_time, "duration_hours": hours, "task_nature": "Work", "unplanned": 1,
			"sessions": [{"session_date": day, "from_time": from_time, "to_time": to_time, "hours": hours, "logged_via": "Manual", "task_nature": "Work", "notes": WORK_NOTES}],
		}).insert(ignore_permissions=True)

	def test_a_session_from_midnight_still_overlaps(self):
		"""Midnight reads back as timedelta(0), so a session from 00:00 once escaped the rule."""
		day = self._past_day(1)
		emp = self._make_user("overlap-midnight@example.com")
		frappe.set_user(emp)
		self._logged(emp, day, "00:00:00", "01:00:00", 1.0)
		with self.assertRaises(frappe.ValidationError):
			self._logged(emp, day, "00:30:00", "01:30:00", 1.0)
		self._logged(emp, day, "01:00:00", "02:00:00", 1.0)

	def test_the_refusal_names_readable_times(self):
		"""A time typed as "14:34" was padded to "00014", which nobody can read."""
		day = self._past_day(1)
		emp = self._make_user("overlap-words@example.com")
		frappe.set_user(emp)
		self._logged(emp, day, "14:34:00", "14:36:00", 0.03)
		with self.assertRaisesRegex(frappe.ValidationError, r"14:35.14:40.*14:34.14:36"):
			self._logged(emp, day, "14:35", "14:40", 0.08)

	def test_time_can_go_on_a_project_the_employee_cannot_open(self):
		"""Every other way of logging time allows it, so parking does too."""
		projects = frappe.get_all("Project", pluck="name", limit=1)
		if not projects:
			self.skipTest("No Project on this site")
		emp = self._make_user("park-project@example.com")
		frappe.set_user(emp)
		self.assertFalse(frappe.has_permission("Project", "read", projects[0]))
		parked = self._park()
		res = parked_sessions.close_parked_session(
			parked["park_id"], session_date=self._past_day(1), from_time="09:00", to_time="10:00", notes=WORK_NOTES, project=projects[0]
		)
		self.assertEqual(frappe.db.get_value("Planned Work Block", {"employee": emp}, "project"), projects[0], res)
		parked = self._park(project=projects[0])
		with self.assertRaises(frappe.ValidationError):
			parked_sessions.close_parked_session(
				parked["park_id"], session_date=self._past_day(2), from_time="09:00", to_time="10:00", notes=WORK_NOTES, project="No such project"
			)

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
			notes=WORK_NOTES,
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
		self.assertLessEqual(abs(resumed["active_session"]["startTime"] - now_ms), 5000)
		self.assertTrue(any(x["park_id"] == pid for x in resumed["parked_sessions"]))

	def _park(self, minutes=30, **session):
		started = parked_sessions._now_ms(now_datetime() - timedelta(minutes=minutes))
		payload = {"start_time_ms": started, "notes": "Parked work", "task_nature": "Work", **session}
		return parked_sessions.park_current_session(current_session=payload)["parked_item"]

	def test_started_session_is_read_back_by_every_device(self):
		emp = self._make_user("park-sync@example.com")
		frappe.set_user(emp)
		started = parked_sessions._now_ms(now_datetime() - timedelta(minutes=10))
		res = parked_sessions.park_and_start_session(
			current_session={"start_time_ms": started, "notes": "First"}, new_title="Urgent fix"
		)
		stored = stopwatch.get_active_session()
		self.assertEqual(stored["trackerNotes"], "Urgent fix")
		self.assertEqual(stored["startTime"], res["active_session"]["startTime"])
		self.assertLess(abs(stored["startTime"] - parked_sessions._now_ms(now_datetime())), 5000)

		parked_sessions.resume_parked_session(
			res["parked_item"]["park_id"],
			current_session={"is_tracking": True, "start_time_ms": started, "notes": "Urgent fix"},
		)
		self.assertEqual(stopwatch.get_active_session()["trackerNotes"], "First")

	def test_parked_work_outlives_the_cache(self):
		emp = self._make_user("park-durable@example.com")
		frappe.set_user(emp)
		item = self._park()
		# Both copies: the one in Redis, and the one this request keeps for itself
		frappe.cache.delete_keys("omnitrack:parked")
		frappe.local.cache.clear()
		self.assertEqual([x["park_id"] for x in parked_sessions.get_parked_sessions()], [item["park_id"]])

	def test_resume_does_not_carry_logged_lines_into_the_new_session(self):
		emp = self._make_user("park-once@example.com")
		frappe.set_user(emp)
		item = self._park(notes_list=["Did step 1"])
		res = parked_sessions.resume_parked_session(item["park_id"])
		self.assertEqual(res["active_session"].get("sessionNotesList") or [], [])
		self.assertEqual(res["parked_sessions"][0]["notes_list"], ["Did step 1"])

		short = self._park(minutes=0, notes_list=["Just begun"])
		res = parked_sessions.resume_parked_session(short["park_id"])
		self.assertEqual(res["active_session"]["sessionNotesList"], ["Just begun"])
		self.assertNotIn(short["park_id"], [x["park_id"] for x in res["parked_sessions"]])

	def test_close_leaves_the_running_session_alone(self):
		emp = self._make_user("park-running@example.com")
		frappe.set_user(emp)
		started = parked_sessions._now_ms(now_datetime() - timedelta(minutes=30))
		res = parked_sessions.park_and_start_session(
			current_session={"start_time_ms": started, "notes": "First"}, new_title="Still running"
		)
		closed = parked_sessions.close_parked_session(
			res["parked_item"]["park_id"], session_date=self._past_day(1), from_time="09:00", to_time="10:00", notes=WORK_NOTES
		)
		self.created_blocks.append(closed["block_name"])
		self.assertEqual(stopwatch.get_active_session()["trackerNotes"], "Still running")

	def test_close_over_midnight_is_kept_on_both_days(self):
		emp = self._make_user("park-night@example.com")
		frappe.set_user(emp)
		item = self._park(notes_list=["Night fix"])
		with patch.object(timesheet, "refresh_after_logging") as refresh:
			closed = parked_sessions.close_parked_session(
				item["park_id"], session_date=self._past_day(3), from_time="23:00", to_time="01:00", notes=WORK_NOTES
			)
		self.created_blocks.append(closed["block_name"])
		rows = frappe.get_all(
			"OmniTrack Work Session",
			filters={"parent": closed["block_name"]},
			fields=["session_date", "hours", "notes"],
			order_by="session_date",
		)
		self.assertEqual([str(r.session_date) for r in rows], [self._past_day(3), self._past_day(2)])
		self.assertEqual([r.hours for r in rows], [1.0, 1.0])
		self.assertIn("Night fix", rows[0].notes)
		# Task progress and the ERPNext Timesheet follow, as for any logged session
		self.assertEqual([c.args[0].name for c in refresh.call_args_list], [closed["block_name"]])

	def test_refused_close_leaves_no_empty_block(self):
		emp = self._make_user("park-refused@example.com")
		frappe.set_user(emp)
		item = self._park()
		frappe.db.savepoint("refused_close")
		with patch.object(parked_sessions, "log_work_session", side_effect=frappe.ValidationError("refused")):
			with self.assertRaises(frappe.ValidationError):
				parked_sessions.close_parked_session(
					item["park_id"], session_date=self._past_day(1), from_time="09:00", to_time="10:00", notes=WORK_NOTES
				)
		frappe.db.rollback(save_point="refused_close")
		self.assertFalse(frappe.db.exists("Planned Work Block", {"employee": emp}))
		self.assertEqual(len(parked_sessions.get_parked_sessions()), 1)

	def test_tasks_are_put_on_the_block_once(self):
		emp = self._make_user("park-tasks@example.com")
		todos = []
		for text in ("Finish report", "Call vendor"):
			todos.append("todo:" + frappe.get_doc({"doctype": "ToDo", "description": text, "allocated_to": emp}).insert(ignore_permissions=True).name)
		frappe.set_user(emp)
		tasks = [{"ref": todos[0], "status": "Open", "subject": "Finish report"}]
		day = self._past_day(1)
		first = parked_sessions.close_parked_session(
			self._park(session_tasks=tasks)["park_id"], session_date=day, from_time="09:00", to_time="10:00", notes=WORK_NOTES
		)
		self.created_blocks.append(first["block_name"])
		self.assertEqual(frappe.db.count("OmniTrack Block Task", {"parent": first["block_name"]}), 1)

		both = [
			{"ref": todos[0], "status": "Completed", "subject": "Finish report"},
			{"ref": todos[1], "status": "Open", "subject": "Call vendor"},
		]
		again = parked_sessions.close_parked_session(
			self._park(session_tasks=both, block_name=first["block_name"])["park_id"],
			session_date=day, from_time="10:00", to_time="11:00", notes=WORK_NOTES,
		)
		self.assertEqual(again["block_name"], first["block_name"])
		block = frappe.get_doc("Planned Work Block", first["block_name"])
		self.assertEqual([(t.work_item, t.status) for t in block.tasks], [(todos[0], "Completed"), (todos[1], "Open")])
		self.assertEqual(len(block.sessions), 2)
