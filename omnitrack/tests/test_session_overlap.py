# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

"""Two syncs of one running session that land together both succeed, and undo nothing.

One of them once failed with 1020, "Record has changed since last read". Inside a Stop that
rolled back the session just logged, and the Stop still answered "success".

The clash needs two connections and real commits, so run this on a throwaway site only. It uses
a made-up person and removes its rows.
"""

import json
import unittest
from contextlib import contextmanager

import frappe

from omnitrack.api.stopwatch import ENDED_SESSION_KEY, LOGGED_SESSION_KEY, get_active_session, stamp_active_session, sync_active_session, write_active_session

PERSON = "session-overlap@example.invalid"
SESSION = "omnitrack_active_session"
OTHER_WORK = "omnitrack_overlap_check"


def _session(title, rev):
	return {"startTime": 1000, "status": "active", "trackerNotes": title, "sessionNotesList": [title], "linesRev": rev}


class TestSessionOverlap(unittest.TestCase):
	def setUp(self):
		self.mine = frappe.local.db
		frappe.connect(set_admin_as_user=False)
		self.other = frappe.local.db
		frappe.local.db = self.mine
		self.addCleanup(self._leave_nothing)

	def _leave_nothing(self):
		self.other.rollback()
		self.other.close()
		frappe.local.db = self.mine
		frappe.db.rollback()
		frappe.db.delete("DefaultValue", {"parent": PERSON})
		frappe.cache.hdel("omnitrack:active_session", PERSON)
		frappe.cache.hdel(ENDED_SESSION_KEY, PERSON)
		frappe.cache.hdel(LOGGED_SESSION_KEY, PERSON)
		frappe.db.commit()

	def test_a_late_save_never_brings_a_stopped_session_back(self):
		"""Another tab saved the session just after its Stop, and the same hours could be logged twice."""
		sync_active_session(_session("Working", 1), user=PERSON)
		sync_active_session(None, user=PERSON)
		sync_active_session(None, user=PERSON)  # the Stop clears twice: at once, and when it is logged
		self.assertEqual(sync_active_session(_session("Late tab", 2), user=PERSON)["status"], "ended")
		self.assertIsNone(get_active_session(user=PERSON))

	def test_a_stop_that_was_refused_keeps_its_session(self):
		sync_active_session(_session("Working", 1), user=PERSON)
		sync_active_session(None, user=PERSON)
		sync_active_session({**_session("Kept", 2), "resumed": 1}, user=PERSON)
		self.assertEqual(get_active_session(user=PERSON)["trackerNotes"], "Kept")
		sync_active_session(_session("Next line", 3), user=PERSON)
		self.assertEqual(get_active_session(user=PERSON)["trackerNotes"], "Next line")

	def test_a_stop_that_was_saved_is_not_kept_when_its_answer_is_lost(self):
		"""The connection drops after the save: the page thinks the Stop failed and keeps the session."""
		sync_active_session(_session("Working", 1), user=PERSON)
		sync_active_session(None, user=PERSON)
		sync_active_session(None, user=PERSON, logged=True)
		kept = sync_active_session({**_session("Kept", 2), "resumed": 1}, user=PERSON)
		self.assertEqual(kept["status"], "ended")
		self.assertIsNone(get_active_session(user=PERSON))
		sync_active_session({**_session("Next", 3), "startTime": 2000}, user=PERSON)
		self.assertEqual(int(get_active_session(user=PERSON)["startTime"]), 2000)

	def test_the_next_session_starts_as_usual(self):
		sync_active_session(_session("Working", 1), user=PERSON)
		sync_active_session(None, user=PERSON)
		sync_active_session({**_session("Next", 2), "startTime": 2000}, user=PERSON)
		self.assertEqual(int(get_active_session(user=PERSON)["startTime"]), 2000)

	@contextmanager
	def other_request(self):
		frappe.local.db = self.other
		try:
			yield
		finally:
			frappe.local.db = self.mine

	def overlap(self, title, rev):
		"""This request has read the tables; another one then saves the session."""
		frappe.db.rollback()
		frappe.db.sql("select count(*) from `tabDefaultValue`")
		with self.other_request():
			sync_active_session(_session(title, rev), user=PERSON)

	def stored(self):
		rows = frappe.get_all("DefaultValue", {"parent": PERSON, "defkey": SESSION}, pluck="defvalue")
		return [json.loads(r) for r in rows]

	def test_both_syncs_succeed_and_the_newest_is_kept(self):
		sync_active_session(_session("start", 1), user=PERSON)
		self.overlap("other", 2)
		sync_active_session(_session("mine", 3), user=PERSON)
		self.assertEqual([s["trackerNotes"] for s in self.stored()], ["mine"])
		self.assertEqual(frappe.cache.hget("omnitrack:active_session", PERSON), self.stored()[0])

	def test_the_newer_log_wins_when_it_was_saved_first(self):
		sync_active_session(_session("start", 1), user=PERSON)
		self.overlap("newer", 9)
		sync_active_session(_session("older", 3), user=PERSON)
		self.assertEqual([s["trackerNotes"] for s in self.stored()], ["newer"])
		self.assertEqual(frappe.cache.hget("omnitrack:active_session", PERSON), self.stored()[0])

	def test_work_done_before_a_stop_is_not_undone(self):
		sync_active_session(_session("start", 1), user=PERSON)
		self.overlap("other", 2)
		frappe.db.set_default(OTHER_WORK, "logged", parent=PERSON)
		try:
			sync_active_session(None, user=PERSON)  # as log_work_session ends
		except Exception:
			pass
		frappe.db.commit()
		self.assertEqual(frappe.db.count("DefaultValue", {"parent": PERSON, "defkey": OTHER_WORK}), 1)
		self.assertEqual(self.stored(), [])
		self.assertFalse(frappe.cache.hget("omnitrack:active_session", PERSON))

	def test_a_clash_while_writing_is_tried_again(self):
		tries = []

		def write():
			tries.append(1)
			if len(tries) == 1:
				raise frappe.QueryDeadlockError(1020, "Record has changed since last read")
			return "saved"

		self.assertEqual(write_active_session(PERSON, write), "saved")
		self.assertEqual(len(tries), 2)

	def test_only_one_request_writes_at_a_time(self):
		def write():
			with self.other_request(), self.assertRaises(frappe.QueryTimeoutError):
				frappe.db.get_value("User", "Administrator", "name", for_update=True, wait=False)

		write_active_session("Administrator", write)

	def test_a_late_time_stamp_keeps_the_newer_log_and_never_revives_a_session(self):
		sync_active_session(_session("start", 1), user=PERSON)
		self.overlap("newer", 5)
		self.assertTrue(stamp_active_session(PERSON, 1000, {"lastInactivityAlertTime": 7}))
		self.assertEqual([(s["trackerNotes"], s["lastInactivityAlertTime"]) for s in self.stored()], [("newer", 7)])
		sync_active_session(None, user=PERSON)
		self.assertFalse(stamp_active_session(PERSON, 1000, {"lastInactivityAlertTime": 8}))
		self.assertEqual(self.stored(), [])


if __name__ == "__main__":
	unittest.main()
