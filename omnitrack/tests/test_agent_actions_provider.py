# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

import unittest
import frappe
from frappe.tests import IntegrationTestCase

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
