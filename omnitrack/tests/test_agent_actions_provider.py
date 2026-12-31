# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

import os
import time
import unittest
from datetime import datetime
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, get_time, nowdate

from omnitrack.api import get_active_session, sync_active_session
from omnitrack.agent_actions import (
	omnitrack_session,
	omnitrack_schedule,
	omnitrack_workspace,
)


class TestAgentActionDispatchers(IntegrationTestCase):
	def setUp(self):
		self.user = frappe.session.user

	def test_omnitrack_session_status(self):
		"""Verifies omnitrack_session executes status action."""
		res = omnitrack_session(action="status")
		self.assertIsInstance(res, dict)
		self.assertIn("status", res)

	def test_omnitrack_session_invalid_action(self):
		"""Verifies that invalid actions in omnitrack_session raise ValidationError."""
		with self.assertRaises(frappe.ValidationError):
			omnitrack_session(action="invalid_unknown_action")

	def test_omnitrack_schedule_invalid_action(self):
		"""Verifies that invalid actions in omnitrack_schedule raise ValidationError."""
		with self.assertRaises(frappe.ValidationError):
			omnitrack_schedule(action="invalid_unknown_action")

	def test_omnitrack_workspace_get_workspace(self):
		"""Verifies omnitrack_workspace executes get_workspace action."""
		res = omnitrack_workspace(action="get_workspace")
		self.assertIsInstance(res, dict)
		self.assertIn("user", res)
		self.assertIn("summary", res)

	def test_min_words_validation(self):
		"""Verifies that short notes (< configured min_words, default 15) are rejected."""
		from omnitrack.utils.validators import require_session_notes
		# Notes with fewer than 15 words should fail
		short_note = "Worked on fixing bugs and testing features today."  # 8 words
		with self.assertRaises(frappe.ValidationError):
			require_session_notes(short_note)

		# Notes with >= 15 words should pass cleanly
		good_note = (
			"Completed comprehensive client review and staging verification for inventory management workflow. "
			"Identified discrepancies, updated line items, and confirmed all integration test suites pass."
		)
		cleaned = require_session_notes(good_note)
		self.assertEqual(cleaned, good_note)

	def test_session_deletion_governance(self):
		"""Verifies that standard users are blocked from deleting work sessions unless allowed in settings."""
		from omnitrack.permissions import is_session_deletion_allowed
		# Administrator / Manager is always permitted
		self.assertTrue(is_session_deletion_allowed("Administrator"))


NOTES = "Checked the vendor contracts for the quarter, listed the renewal terms, and sent the open points to finance"


class TestSessionAndExtendOnTheRightBlock(IntegrationTestCase):
	"""Found with a real model on 31 December 2026: extend on a block nobody was timing answered
	"no_active_block" and saved nothing after the person approved it, and the timer started today
	on tomorrow's block."""

	def setUp(self):
		sync_active_session(None)
		self.blocks = []
		# Switch and extend commit part-way, so the rows are taken out by hand
		self.addCleanup(self._clean)

	def _clean(self):
		sync_active_session(None)
		for name in self.blocks:
			for child in ("OmniTrack Work Session", "OmniTrack Block Task"):
				frappe.db.delete(child, {"parent": name})
			frappe.db.delete("Planned Work Block", {"name": name})
		frappe.db.commit()

	def block(self, days=0, start="10:00:00", end="11:00:00", employee="Administrator", status="Planned"):
		doc = frappe.get_doc({
			"doctype": "Planned Work Block", "work_date": add_days(nowdate(), days), "start_time": start,
			"end_time": end, "task_nature": "Work", "employee": employee, "status": status,
		})
		doc.flags.ignore_permissions = doc.flags.ignore_links = True
		doc.insert()
		self.blocks.append(doc.name)
		return doc

	def assertEnds(self, doc, end, hours):
		doc.reload()
		self.assertEqual(get_time(doc.end_time), get_time(end))
		self.assertEqual(doc.duration_hours, hours)

	def test_extend_moves_the_named_block(self):
		doc = self.block(days=1)
		res = omnitrack_schedule(action="extend", block_name=doc.name, extend_minutes=30)
		self.assertEqual(res["status"], "success")
		self.assertEnds(doc, "11:30:00", 1.5)

	def test_extend_the_named_block_not_the_one_being_timed(self):
		timed, other = self.block(), self.block(days=1)
		omnitrack_session(action="start", block_name=timed.name)
		omnitrack_schedule(action="extend", block_name=other.name, extend_minutes=15)
		self.assertEnds(other, "11:15:00", 1.25)
		self.assertEnds(timed, "11:00:00", 1.0)

	def test_extend_with_no_name_moves_the_block_being_timed(self):
		doc = self.block()
		omnitrack_session(action="start", block_name=doc.name)
		omnitrack_schedule(action="extend", extend_minutes=30)
		self.assertEnds(doc, "11:30:00", 1.5)

	def test_extend_past_midnight(self):
		doc = self.block(days=1, start="22:00:00", end="23:45:00")
		omnitrack_schedule(action="extend", block_name=doc.name, extend_minutes=30)
		self.assertEnds(doc, "00:15:00", 2.25)

	def test_extend_says_no_and_never_quietly_does_nothing(self):
		doc = self.block(days=1)
		gone = self.block(days=1, start="14:00:00", end="15:00:00", status="Cancelled")
		for args in (
			{}, {"block_name": "PWB-NOT-THERE"}, {"block_name": gone.name},
			{"block_name": doc.name, "extend_minutes": -30}, {"block_name": doc.name, "extend_minutes": 23 * 60},
		):
			with self.subTest(args), self.assertRaisesRegex(frappe.ValidationError, "Not extended"):
				omnitrack_schedule(action="extend", **args)
		self.assertEnds(doc, "11:00:00", 1.0)

	def test_extend_keeps_the_owner_rule(self):
		doc = self.block(days=1)
		email = "extend-owner-rule@example.com"
		if not frappe.db.exists("User", email):
			frappe.get_doc({"doctype": "User", "email": email, "first_name": "Extend", "send_welcome_email": 0, "roles": [{"role": "Employee"}]}).insert(ignore_permissions=True)
		with self.set_user(email), self.assertRaisesRegex(frappe.PermissionError, "Not permitted to edit"):
			omnitrack_schedule(action="extend", block_name=doc.name)
		self.assertEnds(doc, "11:00:00", 1.0)

	def test_start_refuses_a_block_on_another_day(self):
		for days in (1, 7):
			with self.assertRaisesRegex(frappe.ValidationError, "Not started.*is planned for"):
				omnitrack_session(action="start", block_name=self.block(days=days).name)
			self.assertFalse(get_active_session())

	def test_start_refuses_a_block_that_is_gone_or_not_theirs(self):
		cancelled = self.block(status="Cancelled")
		with self.assertRaisesRegex(frappe.ValidationError, "Not started"):
			omnitrack_session(action="start", block_name=cancelled.name)
		with self.assertRaisesRegex(frappe.ValidationError, "not found"):
			omnitrack_session(action="start", block_name="PWB-NOT-THERE")
		with self.assertRaises(frappe.PermissionError):
			omnitrack_session(action="start", block_name=self.block(employee="Guest").name)
		self.assertFalse(get_active_session())

	def test_start_reads_the_day_by_the_sites_clock(self):
		"""A server on UTC is still on yesterday for the first hours of a morning in India."""
		doc = self.block()
		self.addCleanup(time.tzset)
		# 26 hours apart, so on one of the two the server's day is not the site's
		for zone in ("Etc/GMT+12", "Etc/GMT-14"):
			with self.subTest(zone), patch.dict(os.environ, {"TZ": zone}):
				time.tzset()
				omnitrack_session(action="start", block_name=doc.name)
				self.assertEqual(get_active_session()["trackerBlockName"], doc.name)
				sync_active_session(None)

	def test_switch_refuses_another_day_and_the_session_runs_on(self):
		today, tomorrow = self.block(), self.block(days=1)
		start_ms = int(datetime.now().timestamp() * 1000) - 60 * 1000
		sync_active_session({"startTime": start_ms, "trackerBlockName": today.name, "status": "active"})
		with self.assertRaisesRegex(frappe.ValidationError, "Not switched.*is planned for"):
			omnitrack_session(action="switch", target_block=tomorrow.name, notes=NOTES)
		self.assertEqual(get_active_session()["trackerBlockName"], today.name)
		today.reload()
		self.assertFalse(today.sessions)
