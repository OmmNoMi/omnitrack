# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

"""Nothing started by the usual time: one reminder that day, and none when there is no need."""

from unittest.mock import patch

import frappe
from frappe.utils import add_days, get_datetime, nowdate

from omnitrack.notifications import check_start_cues
from omnitrack.tests.test_left_running_site import _Base
from omnitrack.tests.test_stopwatch import _block


class TestStartCue(_Base):
	def setUp(self):
		super().setUp()
		self.today = nowdate()
		keys = (f"omnitrack:usual_starts:{self.today}", f"omnitrack:start_cue:{self.today}:Administrator")
		for key in keys:
			frappe.cache.delete_value(key)
			self.addCleanup(frappe.cache.delete_value, key)
		frappe.db.delete("Planned Work Block", {"work_date": [">=", add_days(self.today, -40)]})
		frappe.db.set_single_value("OmniTrack Settings", "enable_push_notifications", 1)
		# The same weekday a week ago, and four more days: a habit of starting at nine
		for ago in (1, 2, 3, 4, 7):
			self.block(add_days(self.today, -ago), "09:00:00", "10:00:00", actual_hours=1, status="Completed")
			self.block(add_days(self.today, -ago), "15:00:00", "16:00:00", actual_hours=1, status="Completed")

	def block(self, day, start, end, **values):
		doc = _block(work_date=day, start_time=start, end_time=end)
		doc.name = frappe.generate_hash(length=12)
		doc.update(values)
		doc.db_insert()
		return doc

	def at(self, clock):
		with patch("omnitrack.notifications.dispatch_push_notification") as push:
			check_start_cues(test_now=get_datetime(f"{self.today} {clock}"))
		return [c.kwargs for c in push.call_args_list]

	def test_one_reminder_a_day_at_the_usual_time(self):
		self.assertEqual(self.at("09:14:00"), [])
		sent = self.at("09:15:00")
		self.assertEqual([(s["user"], s["alert_type"], s["action_url"]) for s in sent], [("Administrator", "start_cue", "/omnitrack?action=start_cue")])
		self.assertIn("09:00", sent[0]["message"])
		self.assertEqual(self.at("09:16:00"), [])

	def test_too_late_is_left_alone(self):
		self.assertEqual(self.at("09:46:00"), [])

	def test_a_running_timer_needs_no_reminder(self):
		self.run_timer(started=10)
		self.assertEqual(self.at("09:20:00"), [])

	def test_a_timer_left_from_yesterday_does_not_count_as_started(self):
		self.run_timer(started=900, quiet=800, status="parked")
		self.assertEqual(len(self.at("09:20:00")), 1)

	def test_something_logged_today_needs_no_reminder(self):
		self.block(self.today, "08:00:00", "08:30:00", actual_hours=0.5, status="Completed")
		self.assertEqual(self.at("09:20:00"), [])

	def test_a_planned_block_has_its_own_reminder(self):
		plan = self.block(self.today, "09:45:00", "11:00:00", status="Planned")
		self.assertEqual(self.at("09:20:00"), [])
		frappe.db.set_value("Planned Work Block", plan.name, "start_time", "14:00:00")
		self.assertEqual(len(self.at("09:20:00")), 1)

	def test_quiet_when_alerts_are_off_or_it_is_a_holiday(self):
		with patch("omnitrack.notifications._is_public_holiday", return_value=True):
			self.assertEqual(self.at("09:20:00"), [])
		frappe.db.set_single_value("OmniTrack Settings", "enable_push_notifications", 0)
		self.assertEqual(self.at("09:20:00"), [])

	def test_the_holiday_lookup_runs_for_someone_without_an_employee(self):
		from omnitrack.notifications import _is_public_holiday

		self.assertFalse(_is_public_holiday("Guest", self.today))
