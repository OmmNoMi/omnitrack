# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

"""A session left running ends at its last activity and waits; nothing un-parks it but the person.

No site, no DB: the helper is pure and loaded by path, so the mutation tests' copy is tested.
"""

import importlib.util
import os
import unittest

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("session_parking_under_test", os.path.join(APP_DIR, "utils", "session_parking.py"))
sp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sp)

MIN = 60 * 1000
T0 = 1_800_000_000_000


def running(**kw):
	return dict({"startTime": T0, "lastActivityTime": T0 + 10 * MIN, "lastUpdated": T0 + 10 * MIN, "status": "active", "trackerNotes": "n"}, **kw)


class TestIdleStep(unittest.TestCase):
	def at(self, minutes, **kw):
		return sp.idle_step(running(**kw), T0 + (10 + minutes) * MIN)

	def test_asks_at_thirty_and_parks_at_two_hours(self):
		self.assertIsNone(self.at(29))
		self.assertEqual(self.at(30), "ask")
		self.assertEqual(self.at(119), "ask")
		self.assertEqual(self.at(120), "park")

	def test_asks_once_per_quiet_stretch(self):
		"""479 alerts in 24 days: one question stays one question until there is activity."""
		self.assertIsNone(self.at(60, lastInactivityAlertTime=T0 + 40 * MIN))
		self.assertEqual(self.at(60, lastInactivityAlertTime=T0 + 5 * MIN), "ask")
		self.assertEqual(self.at(120, lastInactivityAlertTime=T0 + 40 * MIN), "park")

	def test_a_question_stamped_in_the_future_was_never_asked(self):
		"""Seen live: the old reminder job stamped it 5.5 hours ahead, which silenced it."""
		self.assertEqual(self.at(60, lastInactivityAlertTime=T0 + 390 * MIN), "ask")
		self.assertIsNone(self.at(60, lastInactivityAlertTime=T0 + 62 * MIN))

	def test_a_parked_or_missing_session_is_due_nothing(self):
		self.assertIsNone(sp.idle_step(sp.park(running()), T0 + 999 * MIN))
		self.assertIsNone(sp.idle_step(None, T0))


class TestPark(unittest.TestCase):
	def test_ends_at_the_last_activity_and_keeps_everything(self):
		p = sp.park(running())
		self.assertEqual((p["status"], p["endedAt"]), ("parked", T0 + 10 * MIN))
		self.assertEqual((p["startTime"], p["trackerNotes"]), (T0, "n"))
		self.assertTrue(sp.is_open(p))

	def test_the_clock_stops_there(self):
		p = sp.park(running())
		self.assertEqual(sp.elapsed_seconds(p, T0 + 999 * MIN), 600)
		self.assertEqual(sp.session_end(p, T0 + 999 * MIN), T0 + 10 * MIN)

	def test_resume_loses_no_time(self):
		r = sp.resume(sp.park(running()), T0 + 300 * MIN)
		self.assertEqual(r["status"], "active")
		self.assertEqual(sp.elapsed_seconds(r, T0 + 300 * MIN), 300 * 60)


class TestSettle(unittest.TestCase):
	def setUp(self):
		self.parked = sp.park(running())

	def test_a_page_that_never_heard_does_not_restart_the_clock(self):
		s = sp.settle(self.parked, running(lastActivityTime=T0 + 400 * MIN))
		self.assertEqual((s["status"], s["endedAt"]), ("parked", self.parked["endedAt"]))

	def test_still_working_does(self):
		s = sp.settle(self.parked, running(resumedFrom=self.parked["endedAt"]))
		self.assertEqual((s["status"], s["endedAt"]), ("active", 0))

	def test_an_old_parked_copy_does_not_stop_a_running_one(self):
		self.assertEqual(sp.settle(running(), self.parked)["status"], "active")
		resumed = sp.resume(self.parked, T0 + 300 * MIN)
		self.assertEqual(sp.settle(resumed, self.parked)["status"], "active")

	def test_an_answer_is_about_one_end_only(self):
		"""Answered once, left running again hours later: that end is a new question."""
		later = dict(self.parked, endedAt=T0 + 500 * MIN)
		s = sp.settle(later, running(resumedFrom=self.parked["endedAt"]))
		self.assertEqual(s["status"], "parked")

	def test_another_session_is_taken_as_it_is(self):
		new = running(startTime=T0 + 600 * MIN)
		self.assertEqual(sp.settle(self.parked, new)["status"], "active")
		self.assertEqual(sp.settle(None, self.parked)["status"], "parked")


if __name__ == "__main__":
	unittest.main()
