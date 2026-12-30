# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

"""A Meet is seen only by the people in it, joining records each person's own time, and the same
minutes are never recorded twice, whichever way they arrive."""

import time
from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import flt, get_system_timezone, now_datetime
from omnitrack import importer
from omnitrack.api import analytics, attendance, meet, meet_attendance, planner, stopwatch, timesheet, virtual_room, workstation
from omnitrack.api.timesheet import append_session_rows
from omnitrack.permissions import has_work_block_permission

ORGANISER = "att_org@example.com"
MEMBER = "att_member@example.com"
OUTSIDER = "att_outsider@example.com"
CLIENT = "att_client@example.com"
SECRET = "Quarterly salaries"


class TestMeetAttendance(FrappeTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		for email, role in ((ORGANISER, "OmniTrack User"), (MEMBER, "OmniTrack User"), (OUTSIDER, "OmniTrack User"), (CLIENT, "OmniTrack Client")):
			if not frappe.db.exists("User", email):
				frappe.get_doc({
					"doctype": "User", "email": email, "first_name": email.split("@")[0], "enabled": 1,
					"user_type": "System User", "send_welcome_email": 0,
				}).insert(ignore_permissions=True).add_roles(role)
			self._clear_timer(email)
		# Every test starts from no recorded time at all
		frappe.db.savepoint("attendance_test")
		# A commit inside the code under test would end the savepoint and leave rows behind
		no_commit = patch.object(frappe.db, "commit")
		no_commit.start()
		self.addCleanup(no_commit.stop)
		# Noon, two days ago: far from midnight and still inside the days that can be logged
		self.day = (now_datetime() - timedelta(days=2)).replace(hour=12, minute=0, second=0, microsecond=0)
		self.series = frappe.generate_hash(length=10)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="attendance_test")
		for email in (ORGANISER, MEMBER, OUTSIDER):
			self._clear_timer(email)
		super().tearDown()

	def _clear_timer(self, user):
		frappe.set_user(user)
		stopwatch.sync_active_session(None)
		frappe.set_user("Administrator")
		frappe.cache.hdel(stopwatch.TIMER_CLEARED_KEY, user)

	def _meet(self, start=None, minutes=60, people=(ORGANISER, MEMBER), project=None, series=None):
		"""One Meet: a block per person, each naming everyone, owned by the organiser."""
		start = start or self.day
		end = start + timedelta(minutes=minutes)
		blocks = {}
		for person in people:
			doc = frappe.get_doc({
				"doctype": "Planned Work Block", "employee": person, "work_date": start.date(),
				"start_time": start.strftime("%H:%M:%S"), "end_time": end.strftime("%H:%M:%S"),
				"duration_hours": minutes / 60, "status": "Planned", "work_item_label": f"Meet: {SECRET}",
				"meet_series_id": series or self.series, "meet_join_url": "https://meet.google.com/aaa-bbbb-ccc",
				"project": project,
			})
			doc.flags.ignore_past_block_lock = True
			doc.flags.ignore_links = True
			doc.insert(ignore_permissions=True)
			blocks[person] = doc.name
		for name in blocks.values():
			doc = frappe.get_doc("Planned Work Block", name)
			for person in people:
				doc.append("meet_participants", {
					"participant_type": "Internal User", "user": person, "display_name": person,
					"linked_block": blocks[person], "rsvp_status": "Accepted" if person == people[0] else "Pending",
				})
			doc.flags.ignore_past_block_lock = True
			doc.flags.ignore_links = True
			doc.save(ignore_permissions=True)
			frappe.db.set_value("Planned Work Block", name, "owner", people[0], update_modified=False)
		return blocks

	def _as(self, user, fn, at, *args, **kwargs):
		"""Call fn as this person at this moment."""
		frappe.set_user(user)
		try:
			with patch.object(meet_attendance, "now_datetime", return_value=at):
				return fn(*args, **kwargs)
		finally:
			frappe.set_user("Administrator")

	def _at(self, minutes):
		return self.day + timedelta(minutes=minutes)

	def _tick(self, minutes):
		return meet_attendance.record_finished_attendance(self._at(minutes))

	def _timer(self, user, started):
		"""A stopwatch of theirs, running since `started`."""
		ms = started.replace(tzinfo=ZoneInfo(get_system_timezone())).timestamp() * 1000 if started else 0
		return patch.object(meet_attendance, "read_active_session", side_effect=lambda u: {"startTime": ms} if u == user and ms else None)

	def _rows(self, user):
		return frappe.db.sql(
			"""SELECT s.session_date, s.from_time, s.to_time, s.hours FROM `tabOmniTrack Work Session` s
			JOIN `tabPlanned Work Block` b ON b.name = s.parent WHERE b.employee = %s ORDER BY 1, 2""", user, as_dict=True)

	def _minutes(self, user):
		"""Total minutes recorded for a person, after proving no two of their sessions overlap."""
		spans = sorted(
			(datetime.combine(r.session_date, datetime.min.time()) + r.from_time, datetime.combine(r.session_date, datetime.min.time()) + r.to_time)
			for r in self._rows(user)
		)
		for (_s, end), (start, _e) in zip(spans, spans[1:]):
			self.assertLessEqual(end, start, f"overlapping sessions: {spans}")
		return round(sum(flt(r.hours) for r in self._rows(user)) * 60)

	def _log(self, user, start_min, end_min):
		"""An ordinary session on a separate block of the same person."""
		start, end = self._at(start_min), self._at(end_min)
		doc = frappe.get_doc({
			"doctype": "Planned Work Block", "employee": user, "work_date": start.date(), "status": "Planned",
			"start_time": start.strftime("%H:%M:%S"), "end_time": end.strftime("%H:%M:%S"),
			"duration_hours": (end - start).total_seconds() / 3600, "work_item_label": "Desk work",
		})
		append_session_rows(doc, str(start.date()), start.strftime("%H:%M:%S"), end.strftime("%H:%M:%S"), notes="Desk work")
		doc.flags.ignore_past_block_lock = True
		doc.insert(ignore_permissions=True)
		return doc.name

	# --- Two requests at once, and ERPNext Timesheets --------------------------------------

	def test_a_join_that_clashes_with_another_tab_is_tried_again(self):
		name = self._meet()[MEMBER]
		real, calls = meet_attendance._own_meet, []

		def refused_once(block_name):
			calls.append(block_name)
			if len(calls) == 1:
				raise frappe.QueryDeadlockError("Record has changed since last read")
			return real(block_name)

		with patch.object(meet_attendance, "_own_meet", side_effect=refused_once), patch.object(frappe.db, "rollback") as rollback:
			res = self._as(MEMBER, meet_attendance.join_meet, self._at(5), name)
		self.assertEqual(res["attendance"], "Joined")
		self.assertEqual(len(calls), 2)
		rollback.assert_called_once()

	def test_a_clash_that_never_ends_is_still_reported(self):
		name = self._meet()[MEMBER]
		with patch.object(meet_attendance, "_own_meet", side_effect=frappe.QueryDeadlockError("busy")), \
		     patch.object(frappe.db, "rollback"), patch("omnitrack.utils.clash_retry.time.sleep"):
			with self.assertRaises(frappe.QueryDeadlockError):
				self._as(MEMBER, meet_attendance.leave_meet, self._at(5), name)
		self.assertFalse(frappe.flags.retrying_on_clash)

	def test_approving_a_day_makes_timesheets_for_worked_time_only(self):
		"""A Meet nobody joined, or one the stopwatch already covers, must not be billed as planned."""
		missed = self._meet(start=self._at(120))[MEMBER]
		covered = self._meet(series=frappe.generate_hash(length=10))[MEMBER]
		worked = self._log(MEMBER, 0, 60)
		self._as(MEMBER, meet_attendance.join_meet, self._at(0), covered)
		self._tick(61)
		self.assertEqual(frappe.db.get_value("Planned Work Block", covered, "meet_attendance"), "Covered")
		with patch.object(timesheet, "get_timesheet_sync_mode", return_value="On Approval"), \
		     patch.object(timesheet, "create_timesheet_from_work_block", return_value=None) as create:
			res = timesheet.approve_work_blocks(employee=MEMBER, work_date=str(self.day.date()))
		self.assertEqual({b["block_name"] for b in res["approved_blocks"]}, {missed, covered, worked})
		self.assertEqual([c.args[0] for c in create.call_args_list], [worked])
		self.assertEqual(res["total_approved_hours"], 1)

	def test_a_meet_without_recorded_time_never_becomes_a_timesheet(self):
		name = self._meet()[MEMBER]
		real_exists = frappe.db.exists
		with patch.object(frappe.db, "exists", side_effect=lambda dt, *a, **k: True if (dt, *a) == ("DocType", "Timesheet") else real_exists(dt, *a, **k)), \
		     patch.object(frappe, "new_doc", side_effect=AssertionError("a Timesheet was made")):
			self.assertIsNone(timesheet.create_timesheet_from_work_block(name, force=True))

	# --- Who sees a Meet ------------------------------------------------------------------

	def _seen_by(self, user, blocks):
		frappe.set_user(user)
		try:
			names = set(blocks.values())
			feeds = {
				"meets": str(meet.get_meets_for_user(user)),
				"list": str(frappe.get_list("Planned Work Block", filters={"name": ["in", list(names)]}, fields=["name", "work_item_label"])),
				"planner": str(planner.get_planner_data(start_date=str(self.day.date()), end_date=str(self.day.date()))),
				"workstation": str(workstation.get_workstation_data(work_date=str(self.day.date()))),
			}
			seen = {k for k, text in feeds.items() if SECRET in text or any(n in text for n in names)}
			if any(has_work_block_permission(frappe.get_doc("Planned Work Block", n)) for n in names):
				seen.add("document")
			return seen
		finally:
			frappe.set_user("Administrator")

	def test_only_the_people_in_a_meet_see_it(self):
		project = frappe.get_all("Project", pluck="name", limit=1)[0]
		blocks = self._meet(project=project)
		desk = self._log(MEMBER, 200, 230)
		frappe.db.set_value("Planned Work Block", desk, "project", project)
		with patch("omnitrack.permissions.projects_for", return_value=[project]):
			self.assertEqual(self._seen_by(OUTSIDER, blocks), set(), "a member of the same project")
			self.assertEqual(self._seen_by(CLIENT, blocks), set(), "a client on the same project")
			# Hiding Meets must not hide the project's ordinary plan
			self.assertTrue(has_work_block_permission(frappe.get_doc("Planned Work Block", desk), user=OUTSIDER))
			self.assertIn("list", self._seen_by(OUTSIDER, {"desk": desk}))
		self.assertTrue({"list", "document"} <= self._seen_by(MEMBER, blocks))

	def test_a_huddle_is_hidden_from_the_rest_of_the_project(self):
		project = frappe.get_all("Project", pluck="name", limit=1)[0]
		block = virtual_room._create_huddle_block(MEMBER, None, 15, SECRET, now_datetime(), now_datetime() + timedelta(minutes=15), project=project)
		with patch("omnitrack.permissions.projects_for", return_value=[project]):
			self.assertEqual(self._seen_by(OUTSIDER, {"x": block.name}), set())

	def test_nobody_reads_or_changes_a_colleagues_blocks_by_name(self):
		"""These answered any signed-in user, whoever the block or the hours belonged to."""
		blocks = self._meet()
		theirs = blocks[MEMBER]
		status = frappe.db.get_value("Planned Work Block", theirs, "status")
		day = str(self.day.date())
		before = frappe.db.count("Planned Work Block", {"employee": MEMBER})
		item = {"doctype": "Planned Work Block", "doc": {"employee": MEMBER, "work_date": day, "start_time": "09:00:00", "end_time": "10:00:00"}}
		frappe.set_user(OUTSIDER)
		for call in (
			lambda: analytics.get_user_heatmap_data(user=MEMBER),
			lambda: analytics.calculate_plan_adherence_index(employee=MEMBER, from_date=day, to_date=day),
			lambda: planner.toggle_work_block_status(theirs),
			lambda: planner.create_planned_work_block(work_date=day, employee=MEMBER),
			lambda: attendance.process_offline_sync({"mutations": [item]}),
			lambda: importer.remap_work_block_users({OUTSIDER: [MEMBER]}),
		):
			with self.assertRaises(frappe.PermissionError):
				call()
		with patch.dict(frappe.local.form_dict, {"cmd": "omnitrack.api.create_timesheet_from_work_block"}):
			with self.assertRaises(frappe.PermissionError):
				timesheet.create_timesheet_from_work_block(theirs, force=True)
		self.assertEqual([row["user"] for row in analytics.get_team_heatmap_data()["team"]], [OUTSIDER])
		self.assertEqual(analytics.calculate_plan_adherence_index(from_date=day, to_date=day)["total_hours"], 0)
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.count("Planned Work Block", {"employee": MEMBER}), before)
		self.assertEqual(frappe.db.get_value("Planned Work Block", theirs, "status"), status)

	def test_people_still_reach_their_own_hours(self):
		blocks = self._meet()
		frappe.set_user(MEMBER)
		self.assertIn("matrix", analytics.get_user_heatmap_data())
		self.assertIn("pai", analytics.calculate_plan_adherence_index(employee=MEMBER))
		self.assertEqual(planner.toggle_work_block_status(blocks[MEMBER])["name"], blocks[MEMBER])

	def test_nobody_can_join_leave_or_cancel_someone_elses_meet(self):
		blocks = self._meet()
		for user in (OUTSIDER, CLIENT, "Guest"):
			for fn in (meet_attendance.join_meet, meet_attendance.leave_meet, meet.cancel_meet):
				with self.assertRaises(frappe.PermissionError, msg=f"{user} {fn.__name__}"):
					self._as(user, fn, self._at(1), blocks[MEMBER])
		# Not even another person in the same Meet
		with self.assertRaises(frappe.PermissionError):
			self._as(MEMBER, meet_attendance.join_meet, self._at(1), blocks[ORGANISER])
		self.assertEqual(self._minutes(MEMBER) + self._minutes(ORGANISER), 0)

	# --- Joining records time -------------------------------------------------------------

	def test_joining_records_each_persons_own_time(self):
		blocks = self._meet()
		self._as(ORGANISER, meet_attendance.join_meet, self._at(-5), blocks[ORGANISER])
		self._as(MEMBER, meet_attendance.join_meet, self._at(20), blocks[MEMBER])
		self.assertEqual(self._tick(59), [])
		self.assertEqual(set(self._tick(60)), set(blocks.values()))
		# Early counts from the start, late from the moment they came in
		self.assertEqual((self._minutes(ORGANISER), self._minutes(MEMBER)), (60, 40))
		self.assertEqual(frappe.db.get_value("Planned Work Block", blocks[ORGANISER], ["status", "meet_attendance"]), ("Logged (Full)", "Recorded"))
		self.assertEqual(frappe.db.get_value("Planned Work Block", blocks[MEMBER], ["status", "meet_attendance"]), ("Logged (Partial)", "Recorded"))
		# The minute job keeps running
		self.assertEqual((self._tick(61), self._tick(300)), ([], []))
		self.assertEqual((self._minutes(ORGANISER), self._minutes(MEMBER)), (60, 40))

	def test_not_joining_records_nothing(self):
		blocks = self._meet()
		self._as(ORGANISER, meet_attendance.join_meet, self._at(0), blocks[ORGANISER])
		self._tick(60)
		self.assertEqual((self._minutes(ORGANISER), self._minutes(MEMBER)), (60, 0))

	def test_joining_accepts_the_invitation(self):
		blocks = self._meet()
		self._as(MEMBER, meet_attendance.join_meet, self._at(0), blocks[MEMBER])
		for name in blocks.values():
			self.assertEqual(frappe.db.get_value("OmniTrack Meet Participant", {"parent": name, "user": MEMBER}, "rsvp_status"), "Accepted")

	def test_opening_the_link_long_before_or_after_does_not_count(self):
		blocks = self._meet()
		self.assertTrue(self._as(MEMBER, meet_attendance.join_meet, self._at(-60), blocks[MEMBER])["too_early"])
		with self.assertRaises(frappe.ValidationError):
			self._as(MEMBER, meet_attendance.join_meet, self._at(60), blocks[MEMBER])
		self._tick(61)
		self.assertEqual(self._minutes(MEMBER), 0)

	def test_joining_twice_and_coming_back_is_counted_once(self):
		block = self._meet()[MEMBER]
		join, leave = meet_attendance.join_meet, meet_attendance.leave_meet
		self._as(MEMBER, join, self._at(0), block)
		self._as(MEMBER, join, self._at(5), block)  # a second tab
		self._as(MEMBER, leave, self._at(20), block)
		self._as(MEMBER, leave, self._at(21), block)
		self.assertEqual(self._minutes(MEMBER), 20)
		self._as(MEMBER, join, self._at(40), block)
		self._tick(60)
		self.assertEqual(self._minutes(MEMBER), 40)

	def test_leaving_the_same_minute_records_nothing(self):
		block = self._meet()[MEMBER]
		self._as(MEMBER, meet_attendance.join_meet, self._at(10), block)
		self._as(MEMBER, meet_attendance.leave_meet, self._at(10), block)
		self.assertEqual(self._minutes(MEMBER), 0)
		self.assertFalse(frappe.db.get_value("Planned Work Block", block, "meet_attendance"))

	def test_overnight_meet_is_recorded_once_on_both_days(self):
		self.day = self.day.replace(hour=23, minute=30) - timedelta(days=1)
		block = self._meet()[MEMBER]
		self._as(MEMBER, meet_attendance.join_meet, self._at(0), block)
		self._tick(60)
		self._tick(61)
		self.assertEqual(self._minutes(MEMBER), 60)
		self.assertEqual(len(self._rows(MEMBER)), 2)

	# --- The same time is never recorded twice --------------------------------------------

	def test_two_meets_at_once_share_the_time(self):
		first = self._meet()[MEMBER]
		second = self._meet(start=self._at(30), series="other-series")[MEMBER]
		self._as(MEMBER, meet_attendance.join_meet, self._at(0), first)
		self._as(MEMBER, meet_attendance.join_meet, self._at(30), second)
		self._tick(90)
		self.assertEqual(self._minutes(MEMBER), 90)

	def test_time_already_logged_by_hand_is_not_added_again(self):
		block = self._meet()[MEMBER]
		self._log(MEMBER, 10, 25)
		self._as(MEMBER, meet_attendance.join_meet, self._at(0), block)
		self._tick(60)
		self.assertEqual(self._minutes(MEMBER), 60)

	def test_a_meet_fully_logged_elsewhere_adds_nothing(self):
		block = self._meet()[MEMBER]
		self._log(MEMBER, -10, 70)
		self._as(MEMBER, meet_attendance.join_meet, self._at(0), block)
		self._tick(60)
		self.assertEqual(self._minutes(MEMBER), 80)
		self.assertEqual(frappe.db.get_value("Planned Work Block", block, ["status", "meet_attendance"]), ("Completed", "Covered"))

	def test_a_session_that_starts_at_midnight_is_seen(self):
		self.day = self.day.replace(hour=0)
		block = self._meet()[MEMBER]
		self._log(MEMBER, 0, 30)
		self._as(MEMBER, meet_attendance.join_meet, self._at(0), block)
		self._tick(60)
		self.assertEqual(self._minutes(MEMBER), 60)

	def test_a_running_stopwatch_keeps_its_own_time(self):
		block = self._meet()[MEMBER]
		self._as(MEMBER, meet_attendance.join_meet, self._at(0), block)
		with self._timer(MEMBER, self._at(15)):
			self.assertEqual(self._tick(60), [])
			self.assertEqual(self._minutes(MEMBER), 0)
		self._log(MEMBER, 15, 80)  # stopped at 80
		self._tick(81)
		self.assertEqual(self._minutes(MEMBER), 80)

	def test_a_stopwatch_started_after_the_meet_does_not_hold_it(self):
		block = self._meet()[MEMBER]
		self._as(MEMBER, meet_attendance.join_meet, self._at(0), block)
		with self._timer(MEMBER, self._at(60)):
			self.assertEqual(self._tick(61), [block])

	def test_a_stopwatch_just_stopped_is_waited_for(self):
		# The app clears the stopwatch first and saves its session a moment later
		block = self._meet()[MEMBER]
		self._as(MEMBER, meet_attendance.join_meet, self._at(0), block)
		frappe.cache.hset(stopwatch.TIMER_CLEARED_KEY, MEMBER, time.time())
		self.assertEqual(self._tick(60), [])
		self._log(MEMBER, 0, 60)
		frappe.cache.hset(stopwatch.TIMER_CLEARED_KEY, MEMBER, time.time() - 600)
		self._tick(62)
		self.assertEqual(self._minutes(MEMBER), 60)

	def test_clearing_a_running_stopwatch_leaves_the_mark(self):
		frappe.set_user(MEMBER)
		stopwatch.sync_active_session(None)
		self.assertFalse(frappe.cache.hget(stopwatch.TIMER_CLEARED_KEY, MEMBER))
		stopwatch.sync_active_session({"isRunning": True, "startTime": time.time() * 1000 - 60000})
		self.assertTrue(meet_attendance.waits_for_timer(MEMBER, now_datetime()))
		stopwatch.sync_active_session(None)
		self.assertTrue(frappe.cache.hget(stopwatch.TIMER_CLEARED_KEY, MEMBER))

	def test_a_teammates_write_up_only_fills_the_gap(self):
		blocks = self._meet()
		self._as(MEMBER, meet_attendance.join_meet, self._at(20), blocks[MEMBER])
		self._tick(60)
		with patch.object(meet, "can_access_user_data", return_value=True):
			self._as(ORGANISER, meet.cross_file_meet_session, self._at(61), blocks[ORGANISER], "12:00", "13:00", "Pay review")
			self.assertEqual(self._minutes(MEMBER), 60)
			with self.assertRaises(frappe.ValidationError):
				self._as(ORGANISER, meet.cross_file_meet_session, self._at(62), blocks[ORGANISER], "12:00", "13:00", "Pay review")
		self.assertEqual(self._minutes(MEMBER), 60)

	def test_a_write_up_first_then_the_join(self):
		blocks = self._meet()
		self._as(MEMBER, meet_attendance.join_meet, self._at(0), blocks[MEMBER])
		with patch.object(meet, "can_access_user_data", return_value=True):
			self._as(ORGANISER, meet.cross_file_meet_session, self._at(59), blocks[ORGANISER], "12:00", "13:00", "Pay review")
		self._tick(60)
		self.assertEqual(self._minutes(MEMBER), 60)

	# --- Declining and cancelling ----------------------------------------------------------

	def test_recorded_time_survives_a_late_decline(self):
		block = self._meet()[MEMBER]
		self._as(MEMBER, meet_attendance.join_meet, self._at(0), block)
		with self.assertRaises(frappe.ValidationError):
			self._as(MEMBER, meet.rsvp_meet, self._at(1), block, "Declined")
		self._tick(60)
		with self.assertRaises(frappe.ValidationError):
			self._as(MEMBER, meet.rsvp_meet, self._at(61), block, "Declined")
		self.assertEqual(self._minutes(MEMBER), 60)

	def test_a_declined_meet_cannot_be_joined(self):
		block = self._meet()[MEMBER]
		self._as(MEMBER, meet.rsvp_meet, self._at(-60), block, "Declined")
		with self.assertRaises(frappe.ValidationError):
			self._as(MEMBER, meet_attendance.join_meet, self._at(0), block)

	def test_the_organiser_cancels_one_date_or_the_rest(self):
		start = now_datetime().replace(hour=12, minute=0, second=0, microsecond=0) + timedelta(days=1)
		weeks = [self._meet(start=start + timedelta(weeks=i)) for i in range(3)]
		status = lambda: [[frappe.db.get_value("Planned Work Block", n, "status") for n in w.values()] for w in weeks]
		with self.assertRaises(frappe.PermissionError):
			self._as(MEMBER, meet.cancel_meet, now_datetime(), weeks[0][MEMBER])
		feed = self._as(ORGANISER, meet.get_meets_for_user, now_datetime(), ORGANISER)["upcoming_meets"]
		later = {m["name"]: m["has_later_dates"] for m in feed}
		self.assertEqual([later[w[ORGANISER]] for w in weeks], [True, True, False])
		with patch.object(meet, "dispatch_block_notification") as notify:
			self._as(ORGANISER, meet.cancel_meet, now_datetime(), weeks[0][ORGANISER])
			self.assertEqual(status(), [["Cancelled"] * 2, ["Planned"] * 2, ["Planned"] * 2])
			self._as(ORGANISER, meet.cancel_meet, now_datetime(), weeks[1][ORGANISER], following=1)
			self.assertEqual(status(), [["Cancelled"] * 2] * 3)
		# One message per person each time, never one per date
		self.assertEqual([c.kwargs["user"] for c in notify.call_args_list], [MEMBER, MEMBER])

	def _coming(self, days=1, **kwargs):
		noon = now_datetime().replace(hour=12, minute=0, second=0, microsecond=0)
		return self._meet(start=noon + timedelta(days=days), **kwargs)

	def _edit(self, block, user=ORGANISER, **changes):
		"""Save the edit form as the organiser sees it, with these fields changed. Returns who was told what."""
		shown = next((m for m in meet.get_meets_for_user(ORGANISER)["upcoming_meets"] if m["name"] == block), None) or {}
		form = {
			"title": shown.get("title"), "work_date": shown.get("own_date"), "start_time": shown.get("own_start_time"),
			"end_time": shown.get("own_end_time"), "timezone": shown.get("meet_timezone"), "agenda": shown.get("meet_agenda"),
			"participants": [p["user"] for p in shown.get("participants", []) if p["user"]],
			"external_contacts": [{"display_name": p["display_name"]} for p in shown.get("participants", []) if not p["user"]],
			"meet_url": shown.get("meet_join_url"), **changes,
		}
		with patch.object(meet, "dispatch_block_notification") as notify:
			self._as(user, meet.update_meet, now_datetime(), block, **form)
		return {c.kwargs["user"]: c.kwargs["title"].split(":")[0] for c in notify.call_args_list}

	def _reply(self, block, user):
		return frappe.db.get_value("OmniTrack Meet Participant", {"parent": block, "user": user}, "rsvp_status")

	def test_a_new_time_moves_everyone_and_asks_again(self):
		blocks = self._coming(people=(ORGANISER, MEMBER, OUTSIDER))
		self._as(MEMBER, meet.rsvp_meet, now_datetime(), blocks[MEMBER], "Accepted")
		self._as(OUTSIDER, meet.rsvp_meet, now_datetime(), blocks[OUTSIDER], "Declined")
		key = f"{meet.REMINDER_SENT_PREFIX}{blocks[MEMBER]}"
		self.assertTrue(meet._claim_reminder_slot(key))
		told = self._edit(blocks[ORGANISER], start_time="15:00", end_time="15:30")
		self.assertEqual(told, {MEMBER: "Meet moved", OUTSIDER: "Meet moved"})
		for person, block in blocks.items():
			row = frappe.db.get_value("Planned Work Block", block, ["start_time", "end_time", "duration_hours", "status"], as_dict=True)
			self.assertEqual((str(row.start_time), str(row.end_time), row.duration_hours, row.status), ("15:00:00", "15:30:00", 0.5, "Planned"))
			self.assertEqual([self._reply(block, u) for u in blocks], ["Accepted", "Pending", "Pending"], person)
		# The reminder for the old time does not swallow the one for the new time
		self.assertTrue(meet._claim_reminder_slot(key))
		frappe.cache.delete_value(key)

	def test_other_changes_keep_the_replies(self):
		blocks = self._coming(people=(ORGANISER, MEMBER, OUTSIDER))
		self._as(MEMBER, meet.rsvp_meet, now_datetime(), blocks[MEMBER], "Accepted")
		self._as(OUTSIDER, meet.rsvp_meet, now_datetime(), blocks[OUTSIDER], "Declined")
		told = self._edit(blocks[ORGANISER], title="Pay review", agenda="Bring the sheet")
		# Whoever declined is not told about a Meet they are not going to
		self.assertEqual(told, {MEMBER: "Meet changed"})
		self.assertEqual({frappe.db.get_value("Planned Work Block", b, "work_item_label") for b in blocks.values()}, {"Meet: Pay review"})
		self.assertEqual([self._reply(blocks[MEMBER], u) for u in blocks], ["Accepted", "Accepted", "Declined"])
		self.assertEqual(frappe.db.get_value("Planned Work Block", blocks[OUTSIDER], "status"), "Cancelled")

	def test_saving_without_a_change_tells_nobody(self):
		blocks = self._coming()
		self._edit(blocks[ORGANISER])
		stamp = frappe.db.get_value("Planned Work Block", blocks[MEMBER], "modified")
		self.assertEqual(self._edit(blocks[ORGANISER]), {})
		self.assertEqual(frappe.db.get_value("Planned Work Block", blocks[MEMBER], "modified"), stamp)

	def test_people_are_added_and_taken_off(self):
		blocks = self._coming()
		with patch.object(meet, "can_access_user_data", return_value=True):
			told = self._edit(blocks[ORGANISER], participants=[ORGANISER, OUTSIDER], external_contacts=["Client Kim"])
		self.assertEqual(told, {OUTSIDER: "New Meet", MEMBER: "You are no longer in the Meet"})
		self.assertEqual(meet.get_meets_for_user(MEMBER)["upcoming_meets"], [])
		self.assertEqual(frappe.db.get_value("Planned Work Block", blocks[MEMBER], ["status", "paired_block"]), ("Cancelled", None))
		theirs = meet.get_meets_for_user(OUTSIDER)["upcoming_meets"][0]
		self.assertEqual([(p["display_name"] if not p["user"] else p["user"], p["rsvp_status"]) for p in theirs["participants"]],
			[(ORGANISER, "Accepted"), (OUTSIDER, "Pending"), ("Client Kim", "Pending")])
		self.assertEqual(frappe.db.get_value("Planned Work Block", blocks[ORGANISER], "paired_block"), theirs["name"])
		# Taken off, they cannot reply their way back in from a page they still have open
		with self.assertRaises((frappe.ValidationError, frappe.PermissionError)):
			self._as(MEMBER, meet.rsvp_meet, now_datetime(), blocks[MEMBER], "Accepted")

	def test_a_colleague_without_access_cannot_be_added(self):
		blocks = self._coming()
		with self.assertRaises(frappe.PermissionError):
			self._edit(blocks[ORGANISER], participants=[ORGANISER, MEMBER, OUTSIDER])
		with self.assertRaises(frappe.ValidationError):
			self._edit(blocks[ORGANISER], participants=[ORGANISER, CLIENT])
		self.assertEqual(self._reply(blocks[MEMBER], MEMBER), "Pending")

	def test_this_date_or_this_and_later(self):
		weeks = [self._coming(days=1 + 7 * i) for i in range(3)]
		hosts = [w[ORGANISER] for w in weeks]
		slots = lambda w: {(str(frappe.db.get_value("Planned Work Block", b, "work_date")), str(frappe.db.get_value("Planned Work Block", b, "start_time"))) for b in w.values()}
		day = lambda n: str((now_datetime() + timedelta(days=n)).date())
		self._edit(hosts[2], start_time="09:00", end_time="10:00")
		self.assertEqual([slots(w) for w in weeks], [{(day(1), "12:00:00")}, {(day(8), "12:00:00")}, {(day(15), "9:00:00")}])
		# A new title for the rest leaves a date with its own time where it is
		self._edit(hosts[0], title="Renamed", following=1)
		self.assertEqual(slots(weeks[2]), {(day(15), "9:00:00")})
		self.assertEqual({frappe.db.get_value("Planned Work Block", h, "work_item_label") for h in hosts}, {"Meet: Renamed"})
		# A new day and time moves this one and the later ones, not the one before
		told = self._edit(hosts[1], work_date=day(9), start_time="16:00", end_time="17:00", following=1)
		self.assertEqual(told, {MEMBER: "Meet moved"})
		self.assertEqual([slots(w) for w in weeks], [{(day(1), "12:00:00")}, {(day(9), "16:00:00")}, {(day(16), "16:00:00")}])

	def test_later_dates_keep_the_clock_time_of_their_own_zone(self):
		"""New York changes its clocks on 14 March 2027: 10:00 there is a different hour here after it."""
		with patch.object(meet, "now_datetime", return_value=datetime(2027, 3, 1)), patch.object(meet, "check_plan_date"):
			weeks = [self._meet(start=datetime(2027, 3, 10, 12) + timedelta(weeks=i)) for i in range(2)]
			with patch.object(meet, "dispatch_block_notification"):
				self._as(ORGANISER, meet.update_meet, datetime(2027, 3, 1), weeks[0][ORGANISER], following=1, title="NY",
					work_date="2027-03-10", start_time="10:00", end_time="11:00", timezone="America/New_York", participants=[MEMBER])
		for w in weeks:
			block = frappe.db.get_value("Planned Work Block", w[MEMBER], ["work_date", "start_time", "end_time", "meet_timezone"], as_dict=True)
			self.assertEqual([t.strftime("%H:%M") for t in meet._own_time(block)], ["10:00", "11:00"])
		first, second = (frappe.db.get_value("Planned Work Block", w[MEMBER], "start_time") for w in weeks)
		self.assertNotEqual(first, second)

	def test_only_the_organiser_changes_a_meet_and_only_before_it_starts(self):
		blocks = self._coming()
		for user, block in ((MEMBER, blocks[MEMBER]), (MEMBER, blocks[ORGANISER]), (OUTSIDER, blocks[ORGANISER]), (ORGANISER, blocks[MEMBER])):
			with self.assertRaises(frappe.PermissionError):
				self._edit(block, user=user, title="Mine now", work_date="2099-01-01", start_time="10:00", end_time="11:00")
		times = {"title": "Late", "work_date": blocks and str((now_datetime() + timedelta(days=3)).date()), "start_time": "10:00", "end_time": "11:00"}
		with self.assertRaisesRegex(frappe.ValidationError, "already started"):
			self._edit(self._meet()[ORGANISER], **times)
		frappe.db.set_value("Planned Work Block", blocks[MEMBER], "meet_attendance", "Joined")
		with self.assertRaisesRegex(frappe.ValidationError, "already joined"):
			self._edit(blocks[ORGANISER], title="Late")
		self.assertEqual(frappe.db.get_value("Planned Work Block", blocks[ORGANISER], "work_item_label"), f"Meet: {SECRET}")

	def test_a_meet_cannot_be_moved_into_the_past(self):
		blocks = self._coming()
		with self.assertRaises(frappe.ValidationError):
			self._edit(blocks[ORGANISER], work_date=str((now_datetime() - timedelta(days=1)).date()))

	def test_a_cancelled_meet_cannot_be_accepted_or_changed(self):
		blocks = self._coming()
		with patch.object(meet, "dispatch_block_notification"):
			self._as(ORGANISER, meet.cancel_meet, now_datetime(), blocks[ORGANISER])
		with self.assertRaisesRegex(frappe.ValidationError, "organiser cancelled"):
			self._as(MEMBER, meet.rsvp_meet, now_datetime(), blocks[MEMBER], "Accepted")
		self.assertEqual(frappe.db.get_value("Planned Work Block", blocks[MEMBER], "status"), "Cancelled")
		with self.assertRaisesRegex(frappe.ValidationError, "cancelled"):
			self._edit(blocks[ORGANISER], title="Back", work_date=str((now_datetime() + timedelta(days=3)).date()), start_time="10:00", end_time="11:00")

	def test_the_organisers_task_follows_the_edit(self):
		blocks = self._coming()
		tasks = []
		for subject in ("Old", "New"):
			t = frappe.get_doc({"doctype": "Task", "subject": subject})
			t.flags.ignore_mandatory = True
			tasks.append(t.insert(ignore_permissions=True).name)
		with patch.object(meet.frappe, "has_permission", return_value=True):
			for task in (tasks[0], tasks[1], ""):
				self._edit(blocks[ORGANISER], task=task)
				doc = frappe.get_doc("Planned Work Block", blocks[ORGANISER])
				self.assertEqual((doc.task or "", [r.work_item for r in doc.tasks]), (task, [task] if task else []))
				self.assertFalse(frappe.db.get_value("Planned Work Block", blocks[MEMBER], "task"))

	def test_a_meet_that_has_started_cannot_be_cancelled(self):
		blocks = self._meet()
		with self.assertRaises(frappe.ValidationError):
			self._as(ORGANISER, meet.cancel_meet, now_datetime(), blocks[ORGANISER])

	def test_the_missed_job_leaves_a_joined_meet_alone(self):
		block = self._meet()[MEMBER]
		self._as(MEMBER, meet_attendance.join_meet, self._at(0), block)
		planner.mark_past_unworked_blocks_missed()
		self.assertNotEqual(frappe.db.get_value("Planned Work Block", block, "status"), "Missed")
