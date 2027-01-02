# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

"""A session left running is parked, not lost and not stretched; an entry added by hand leaves the
running one alone; and one entry can be divided between the projects it was worked for."""

import json
import time
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, flt, nowdate

from omnitrack.api import get_active_session, log_work_session, split_work_session, sync_active_session
from omnitrack.api.kept_sessions import discard_kept_session, get_kept_sessions, keep_session_aside
from omnitrack.api.timesheet import get_work_session
from omnitrack.api.stopwatch import heartbeat_active_session, log_catch_up_session, quick_timer_punch
from omnitrack.notifications import check_active_timesheet_reminders
from omnitrack.tests.test_stopwatch import _block

KEY = "omnitrack_active_session"
NOTES = "Worked through the agreed list of changes today and " + " ".join(f"checked item{i}" for i in range(20))


def _ago(minutes):
	return int((time.time() - minutes * 60) * 1000)


class _Base(FrappeTestCase):
	def setUp(self):
		super().setUp()
		# Nothing is committed, so the site keeps none of this; the cache is put back by hand
		held = frappe.cache.hget("omnitrack:active_session", "Administrator")
		self.addCleanup(lambda: frappe.cache.hset("omnitrack:active_session", "Administrator", held) if held else frappe.cache.hdel("omnitrack:active_session", "Administrator"))
		for target in ("frappe.db.commit", "frappe.publish_realtime"):
			p = patch(target)
			p.start()
			self.addCleanup(p.stop)
		# Every user's, so the reminder job here sees this test's session only
		frappe.db.delete("DefaultValue", {"defkey": KEY})
		frappe.cache.hdel("omnitrack:active_session", "Administrator")

	def run_timer(self, started=300, quiet=0, **kw):
		"""A session started `started` minutes ago whose last activity was `quiet` minutes ago."""
		data = {"startTime": _ago(started), "trackerNotes": NOTES, "status": "active", "lastActivityTime": _ago(quiet), "lastUpdated": _ago(quiet), **kw}
		frappe.db.set_default(KEY, json.dumps(data), parent="Administrator")
		frappe.cache.hset("omnitrack:active_session", "Administrator", data)
		return data

	def stored(self):
		return json.loads(frappe.db.get_value("DefaultValue", {"defkey": KEY, "parent": "Administrator"}, "defvalue"))


class TestLeftRunning(_Base):
	def minute(self):
		with patch("omnitrack.notifications.dispatch_push_notification") as push:
			check_active_timesheet_reminders()
			return push.call_count

	def test_asked_once_then_parked_at_the_last_activity(self):
		self.run_timer(quiet=40)
		self.assertEqual(self.minute(), 1)
		self.assertEqual(self.minute(), 0)
		self.assertEqual(self.stored()["status"], "active")
		data = self.run_timer(quiet=130)
		self.assertEqual(self.minute(), 0)
		self.assertEqual((self.stored()["status"], self.stored()["endedAt"]), ("parked", data["lastActivityTime"]))
		self.assertEqual(self.stored()["trackerNotes"], NOTES)
		self.assertEqual(self.minute(), 0)

	def test_a_page_that_wakes_late_cannot_restart_the_clock(self):
		data = self.run_timer(quiet=130)
		self.assertEqual(get_active_session()["status"], "parked")
		sync_active_session({**data, "lastUpdated": _ago(0), "lastActivityTime": _ago(0)})
		self.assertEqual((self.stored()["status"], self.stored()["endedAt"]), ("parked", data["lastActivityTime"]))

	def test_still_working_counts_the_whole_time(self):
		data = self.run_timer(quiet=130)
		self.minute()
		# The page being open is not an answer
		self.assertEqual(heartbeat_active_session(start_time=data["startTime"])["status"], "no_active_session")
		self.assertEqual(self.stored()["status"], "parked")
		self.assertEqual(heartbeat_active_session()["status"], "success")
		self.assertEqual((self.stored()["status"], self.stored()["startTime"]), ("active", data["startTime"]))

	def test_a_session_stopped_meanwhile_does_not_come_back(self):
		from omnitrack.notifications import _store_reminder_result

		data = self.run_timer(quiet=130)
		sync_active_session(None)
		_store_reminder_result("Administrator", data, parked=True)
		self.assertIsNone(get_active_session())


class TestSavesAtOnce(_Base):
	"""Start sends two saves in the same moment, and the database refuses one of them."""

	def refused(self, times, session, wrote_before=0):
		real, calls = frappe.db.set_default, []

		def flaky(*a, **kw):
			calls.append(1)
			if len(calls) <= times:
				raise frappe.QueryDeadlockError
			return real(*a, **kw)

		frappe.db.transaction_writes = wrote_before
		with patch("frappe.db.set_default", side_effect=flaky), patch("frappe.db.rollback") as undone:
			return sync_active_session(session), undone.call_count

	def test_a_refused_start_is_repeated(self):
		start = _ago(1)
		got, undone = self.refused(1, {"startTime": start, "status": "active", "lastUpdated": start})
		self.assertEqual((got["status"], undone), ("success", 1))
		self.assertEqual(self.stored()["startTime"], start)

	def test_a_refused_stop_does_not_leave_the_session(self):
		self.run_timer()
		got, _undone = self.refused(1, None)
		self.assertEqual(got["status"], "cleared")
		self.assertIsNone(get_active_session())

	def test_an_entry_written_first_is_never_undone_in_silence(self):
		with self.assertRaises(frappe.QueryDeadlockError):
			self.refused(1, None, wrote_before=1)

	def test_it_gives_up_aloud(self):
		start = _ago(1)
		with self.assertRaises(frappe.QueryDeadlockError):
			self.refused(3, {"startTime": start, "status": "active", "lastUpdated": start})


class TestEntryByHandKeepsTheTimer(_Base):
	def test_every_way_of_adding_one(self):
		day = add_days(nowdate(), -1)
		block = _block(work_date=day).insert()
		for name, add in {
			"on a block": lambda: log_work_session(block_name=block.name, session_date=day, from_time="09:00:00", to_time="09:30:00", hours=0.5, notes=NOTES, keep_active_session=1),
			"on no block": lambda: quick_timer_punch(action="stop", work_date=day, from_time="13:00", to_time="13:30", duration_seconds=1800, notes=NOTES, deliverable_notes=NOTES, keep_active_session=1),
			"catch-up": lambda: log_catch_up_session(work_date=day, from_time="15:00", to_time="15:30", deliverable_notes=NOTES),
			"catch-up on a block": lambda: log_catch_up_session(work_date=day, from_time="10:00:00", to_time="10:30:00", deliverable_notes=NOTES, target_block=block.name),
		}.items():
			with self.subTest(name):
				data = self.run_timer(started=20)
				add()
				self.assertEqual((get_active_session() or {}).get("startTime"), data["startTime"])


class TestSplit(_Base):
	def setUp(self):
		super().setUp()
		p = patch("omnitrack.api.session_split.get_timesheet_sync_mode", return_value="Manual")
		p.start()
		self.addCleanup(p.stop)
		self.a, self.b = (self.project(x) for x in "AB")

	def project(self, x):
		doc = frappe.get_doc({"doctype": "Project", "project_name": f"Split test {x} {frappe.generate_hash(length=6)}"})
		doc.flags.ignore_permissions = doc.flags.ignore_mandatory = doc.flags.ignore_links = True
		return doc.insert().name

	def entry(self, **kw):
		b = _block(start_time="10:00:00", project=self.a, unplanned=1, status="Completed", **kw)
		b.append("sessions", {"session_date": b.work_date, "from_time": "10:00:00", "to_time": "12:00:00", "hours": 2, "notes": NOTES, "task_nature": "Work"})
		return b.insert()

	def parts(self, a=60, b=60, **kw):
		return [{"project": self.a, "minutes": a, "notes": NOTES}, {"project": self.b, "minutes": b, "notes": NOTES, **kw}]

	def test_half_each_adds_up_and_does_not_overlap(self):
		timer = self.run_timer(started=5)
		doc = self.entry()
		res = split_work_session(doc.sessions[0].name, json.dumps(self.parts()))
		doc.reload()
		other = frappe.get_doc("Planned Work Block", res["created"][0])
		first, second = doc.sessions[0], other.sessions[0]
		self.assertEqual((flt(first.hours), flt(second.hours)), (1.0, 1.0))
		self.assertEqual((str(first.from_time), str(first.to_time)), ("10:00:00", "11:00:00"))
		self.assertEqual((str(second.from_time), str(second.to_time)), ("11:00:00", "12:00:00"))
		self.assertEqual((doc.project, other.project, other.employee, flt(other.actual_hours)), (self.a, self.b, doc.employee, 1.0))
		self.assertEqual(get_active_session()["startTime"], timer["startTime"])
		# The open drawer reads the entry again: it must name the project it now has
		shown = get_work_session(first.name)["block"]["project_name"]
		self.assertEqual(shown, frappe.db.get_value("Project", self.a, "project_name"))

	def test_a_second_press_is_refused(self):
		doc = self.entry()
		split_work_session(doc.sessions[0].name, self.parts())
		count = frappe.db.count("Planned Work Block")
		self.assertRaisesRegex(frappe.ValidationError, "60 minutes", split_work_session, doc.sessions[0].name, self.parts())
		self.assertEqual(frappe.db.count("Planned Work Block"), count)

	def test_refusals_leave_the_entry_alone(self):
		doc = self.entry()
		for name, (parts, why) in {
			"does not add up": (self.parts(60, 50), "must add up"),
			"one part": (self.parts()[:1], "between 2 to"),
			"same project twice": (self.parts(project=self.a), "once"),
			"no project": (self.parts(project=""), "Choose a project"),
			"unknown project": (self.parts(project="NO-SUCH-PROJECT"), "was not found"),
			"no notes": (self.parts(notes=""), "escribe|notes"),
			"zero minutes": (self.parts(120, 0), "at least a minute"),
			"moves the first part": ([dict(self.parts()[0], project=self.b), dict(self.parts()[1], project=self.a)], "own project"),
		}.items():
			with self.subTest(name):
				self.assertRaisesRegex(frappe.ValidationError, why, split_work_session, doc.sessions[0].name, parts)
		doc.reload()
		self.assertEqual(flt(doc.sessions[0].hours), 2.0)

	def test_approved_time_and_other_peoples_time_are_refused(self):
		doc = self.entry()
		doc.db_set("approval_status", "Approved")
		self.assertRaisesRegex(frappe.ValidationError, "approved", split_work_session, doc.sessions[0].name, self.parts())
		doc.db_set("approval_status", "")
		with patch("omnitrack.api.session_split._require_time_owner", side_effect=frappe.PermissionError):
			self.assertRaises(frappe.PermissionError, split_work_session, doc.sessions[0].name, self.parts())


class TestKeptSessions(_Base):
	def setUp(self):
		super().setUp()
		frappe.db.delete("DefaultValue", {"defkey": ["like", "omnitrack%kept%session:%"]})

	def punch(self, kept):
		return quick_timer_punch(action="stop", from_time="09:00:00", to_time="10:00:00", duration_hours=1, notes=NOTES, work_date=nowdate(), keep_active_session=1, kept_start=kept)

	def test_the_old_session_is_kept_and_the_clock_is_free(self):
		data = self.run_timer(quiet=130)
		keep_session_aside(json.dumps({**data, "lastActivityTime": _ago(0)}))
		self.assertIsNone(get_active_session())
		kept = get_kept_sessions()
		self.assertEqual([(s["startTime"], s["endedAt"], s["trackerNotes"]) for s in kept], [(data["startTime"], data["lastActivityTime"], NOTES)])
		keep_session_aside(json.dumps(data))
		self.assertEqual(len(get_kept_sessions()), 1)

	def test_one_still_running_ends_where_the_page_says_never_after_now(self):
		data = self.run_timer(quiet=40)
		keep_session_aside(data, end_ms=_ago(40))
		self.assertAlmostEqual(get_kept_sessions()[0]["endedAt"], _ago(40), delta=5000)
		data = self.run_timer(started=200)
		keep_session_aside(data, end_ms=_ago(-60))
		self.assertLessEqual(get_kept_sessions()[1]["endedAt"], _ago(0))

	def test_a_newer_session_from_another_device_goes_on(self):
		old = {"startTime": _ago(300), "trackerNotes": NOTES, "status": "active"}
		newer = self.run_timer(started=5)
		res = keep_session_aside(old, end_ms=_ago(200))
		self.assertEqual(res["active"]["startTime"], newer["startTime"])
		self.assertEqual(self.stored()["startTime"], newer["startTime"])
		self.assertEqual(len(get_kept_sessions()), 1)

	def test_logged_once_and_the_running_session_goes_on(self):
		old = self.run_timer(quiet=130)
		keep_session_aside(old)
		new = self.run_timer(started=2)
		self.punch(old["startTime"])
		self.assertEqual(get_kept_sessions(), [])
		self.assertEqual(self.stored()["startTime"], new["startTime"])
		self.assertRaisesRegex(frappe.ValidationError, "already logged", self.punch, old["startTime"])
		block = _block(deliverable_notes=NOTES).insert()
		self.assertRaisesRegex(frappe.ValidationError, "already logged", log_work_session, block.name, "09:00:00", "10:00:00", notes=NOTES, session_date=nowdate(), keep_active_session=1, kept_start=old["startTime"])

	def test_discarding_is_the_persons_own_and_a_lost_block_is_let_go(self):
		old = self.run_timer(quiet=130, trackerBlockName="No Such Block")
		keep_session_aside(old)
		self.assertIsNone(get_kept_sessions()[0]["trackerBlockName"])
		frappe.set_user("Guest")
		self.addCleanup(frappe.set_user, "Administrator")
		self.assertRaises(frappe.PermissionError, get_kept_sessions)
		frappe.set_user("Administrator")
		discard_kept_session(old["startTime"])
		self.assertEqual(get_kept_sessions(), [])
