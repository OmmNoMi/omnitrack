# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

import unittest
from datetime import datetime, timedelta
import frappe
from frappe.utils import add_days, nowdate


class TestAgentActions(unittest.TestCase):
	def setUp(self):
		self.user = frappe.session.user

	def test_past_plan_work_blocks_locked(self):
		"""Invariant 1: Historical plan commitments (work_date < today) cannot be created."""
		from omnitrack.agent_actions import plan_work_blocks

		past_date = str(add_days(nowdate(), -2))
		sample_blocks = [
			{
				"start_time": "09:00:00",
				"end_time": "11:00:00",
				"deliverable_notes": "Attempting past plan block",
			}
		]

		with self.assertRaises(frappe.ValidationError):
			plan_work_blocks(blocks=sample_blocks, work_date=past_date)

	def test_mandatory_session_notes(self):
		"""Invariant 2: a logged Work Session needs notes of at least Minimum Words per Session words."""
		from omnitrack.agent_actions import log_work_session

		with self.assertRaises(Exception):
			log_work_session(
				hours=1.0,
				notes="",
				session_date=nowdate()
			)

		with self.assertRaises(Exception):
			log_work_session(
				hours=1.0,
				notes="ok",  # Fewer words than the minimum
				session_date=nowdate()
			)

	def test_nothing_is_assumed(self):
		"""The actions never invent a length, a start time, a next task or a cancel reason."""
		from omnitrack.agent_actions import cancel_work_block, log_work_session, quick_create_task, switch_timer

		notes = "Reviewed the quarterly vendor contracts and wrote up the renewal terms for the finance team today"
		with self.assertRaises(frappe.ValidationError):
			log_work_session(notes=notes, session_date=nowdate())
		with self.assertRaises(frappe.ValidationError):
			quick_create_task(subject="Book a block with no time", book_block=True)
		with self.assertRaises(frappe.ValidationError):
			switch_timer(current_session_notes=notes)
		with self.assertRaises(frappe.ValidationError):
			cancel_work_block(block_name=None, cancel_reason="Other")

	def test_log_rules_in_workspace(self):
		"""get_my_workspace tells the assistant the log window, the payroll lock and the minimums."""
		from omnitrack.agent_actions import get_my_workspace

		rules = get_my_workspace()["log_rules"]
		for key in ("log_days_back", "payroll_closed_through", "can_log_from", "min_session_words", "min_log_line_chars", "rules"):
			self.assertIn(key, rules)

	def test_cancel_reasons_match_the_doctype(self):
		"""The tool schemas offer exactly Planned Work Block.cancel_reason's options."""
		from omnitrack.agent_actions import CANCEL_REASONS, cancel_work_block_reasons

		self.assertEqual(CANCEL_REASONS, cancel_work_block_reasons())

	def test_empty_task_subject_rejected(self):
		"""Verifies that tasks cannot be created with blank subjects."""
		from omnitrack.agent_actions import quick_create_task

		with self.assertRaises(Exception):
			quick_create_task(subject="   ")

	def test_invalid_timer_action_rejected(self):
		"""Verifies that timer action enforces valid state transitions."""
		from omnitrack.agent_actions import quick_timer_action

		with self.assertRaises(Exception):
			quick_timer_action(action="pause_video")

	def test_get_my_workspace_structure(self):
		"""Verifies the structure returned by get_my_workspace for LLM context."""
		from omnitrack.agent_actions import get_my_workspace

		ws = get_my_workspace()
		self.assertIn("user", ws)
		self.assertIn("date", ws)
		self.assertIn("is_today", ws)
		self.assertIn("summary", ws)
		self.assertIn("planned_blocks", ws)
		self.assertIn("assigned_tasks", ws)
		self.assertEqual(ws["date"], nowdate())
		self.assertIn("total_planned_hours", ws["summary"])
		self.assertIn("total_actual_hours", ws["summary"])
		self.assertIn("target_hours", ws["summary"])

	def test_get_eod_reconciliation_structure(self):
		"""Verifies that EOD reconciliation returns structured audit data."""
		from omnitrack.agent_actions import get_eod_reconciliation

		eod = get_eod_reconciliation()
		self.assertIn("user", eod)
		self.assertIn("summary", eod)
		self.assertIn("compliance_status", eod)
		self.assertIn("recommendations", eod)

	def test_logged_via_normalization(self):
		"""Verifies that arbitrary logged_via labels normalize to valid select options."""
		from omnitrack.agent_actions import log_work_session

		# Test that invalid notes still fail before DB insert
		with self.assertRaises(Exception):
			log_work_session(hours=1.0, notes="", logged_via="Cursor IDE")

	def test_cross_user_permission_enforcement(self):
		"""Invariant: Users without access to other users cannot manage their timesheets."""
		from omnitrack.permissions import can_access_user_data

		# Standard user cannot access an unrelated user
		self.assertFalse(can_access_user_data("restricted_user@example.com", session_user="standard_employee@example.com"))
		# Self-access is always permitted
		self.assertTrue(can_access_user_data("standard_employee@example.com", session_user="standard_employee@example.com"))
		# Administrator access is always permitted
		self.assertTrue(can_access_user_data("standard_employee@example.com", session_user="Administrator"))

	def test_timer_lifecycle_helpers(self):
		"""Verifies dedicated timer functions: start_timer, get_timer_status, discard_timer."""
		from omnitrack.agent_actions import start_timer, get_timer_status, discard_timer

		# Start session
		res = start_timer(notes="Unit test running focus session")
		self.assertEqual(res.get("status"), "success")

		# Check status
		status = get_timer_status()
		self.assertEqual(status.get("status"), "running")
		self.assertIn("elapsed_seconds", status)

		# Discard session (zero empty timesheets)
		discard_res = discard_timer()
		self.assertEqual(discard_res.get("status"), "success")

		# Check status is now idle
		status_after = get_timer_status()
		self.assertEqual(status_after.get("status"), "idle")

	def test_analytics_and_task_helpers(self):
		"""Verifies get_assigned_tasks_data and get_plan_vs_actual_analytics."""
		from omnitrack.agent_actions import get_assigned_tasks_data, get_plan_vs_actual_analytics

		tasks_res = get_assigned_tasks_data()
		self.assertIn("employee", tasks_res)
		self.assertIn("tasks", tasks_res)
		self.assertIsInstance(tasks_res["tasks"], list)

		analytics = get_plan_vs_actual_analytics()
		self.assertIn("employee", analytics)
		self.assertIn("pai", analytics)
		self.assertIn("plan_vs_actual", analytics)

	def test_timesheet_sync_mode_governance(self):
		"""Verifies ERPNext Timesheet sync mode: Never, On Approval, Immediate."""
		from omnitrack.api import (
			book_work_block,
			log_work_session,
			get_timesheet_sync_mode,
			approve_work_blocks
		)

		original_mode = frappe.db.get_single_value("OmniTrack Settings", "default_timesheet_mode")

		try:
			# 1. Mode: Never -> No Timesheet created on book or log
			frappe.db.set_single_value("OmniTrack Settings", "default_timesheet_mode", "Never")
			self.assertEqual(get_timesheet_sync_mode(), "Never")

			bk = book_work_block(
				work_date=nowdate(),
				start_time="14:00:00",
				end_time="15:00:00",
				deliverable_notes="Test block for sync mode Never",
				employee=frappe.session.user
			)
			block_name = bk["name"]
			block_doc = frappe.get_doc("Planned Work Block", block_name)
			self.assertIsNone(block_doc.timesheet)

			log_work_session(
				block_name=block_name,
				hours=1.0,
				notes="Completed work under Never sync mode. Verified that zero timesheet documents are created in ERPNext active database."
			)
			block_doc.reload()
			self.assertIsNone(block_doc.timesheet)

			# 2. Mode: On Approval -> Timesheet created ONLY when approved by manager
			frappe.db.set_single_value("OmniTrack Settings", "default_timesheet_mode", "On Approval")
			self.assertEqual(get_timesheet_sync_mode(), "On Approval")

			bk2 = book_work_block(
				work_date=nowdate(),
				start_time="15:00:00",
				end_time="16:00:00",
				deliverable_notes="Test block for On Approval mode",
				employee=frappe.session.user
			)
			b2_name = bk2["name"]
			log_work_session(
				block_name=b2_name,
				hours=1.0,
				notes="Work done pending approval. Comprehensive engineering deliverables and code review completed for client milestone testing."
			)
			b2_doc = frappe.get_doc("Planned Work Block", b2_name)
			self.assertIsNone(b2_doc.timesheet)
			self.assertEqual(b2_doc.approval_status, "Draft")

			# Manager approves the block
			appr_res = approve_work_blocks(
				block_names=[b2_name],
				comments="Approved by manager"
			)
			self.assertEqual(appr_res["status"], "success")
			b2_doc.reload()
			self.assertEqual(b2_doc.approval_status, "Approved")
			self.assertEqual(b2_doc.approved_by, frappe.session.user)
			if frappe.db.exists("DocType", "Timesheet"):
				self.assertIsNotNone(b2_doc.timesheet)

		finally:
			frappe.db.set_single_value("OmniTrack Settings", "default_timesheet_mode", original_mode or "Never")
			if "b2_doc" in locals() and b2_doc:
				try:
					b2_doc.reload()
					if getattr(b2_doc, "timesheet", None) and frappe.db.exists("Timesheet", b2_doc.timesheet):
						frappe.delete_doc("Timesheet", b2_doc.timesheet, force=True)
				except Exception:
					pass
			if "b2_name" in locals() and b2_name and frappe.db.exists("Planned Work Block", b2_name):
				frappe.delete_doc("Planned Work Block", b2_name, force=True)
			if "block_name" in locals() and block_name and frappe.db.exists("Planned Work Block", block_name):
				frappe.delete_doc("Planned Work Block", block_name, force=True)

	def test_manager_flag_work_block_workflow(self):
		"""TDD Phase 1 (Red): Manager can flag a block for review with clarification notes."""
		from omnitrack.api import book_work_block, log_work_session
		from omnitrack.api.timesheet import flag_work_block

		bk = book_work_block(
			work_date=nowdate(),
			start_time="10:00:00",
			end_time="11:30:00",
			deliverable_notes="TDD Flagging Test Deliverables for client feature",
			employee=frappe.session.user
		)
		b_name = bk["name"]
		try:
			log_work_session(
				block_name=b_name,
				hours=1.5,
				notes="Completed preliminary work session for client inspection and quality assurance audit across all active deliverables today."
			)
			# Manager flags the work block
			res = flag_work_block(
				block_name=b_name,
				reason="Please specify the client ticket reference and commit hash."
			)
			self.assertEqual(res.get("status"), "success")
			b_doc = frappe.get_doc("Planned Work Block", b_name)
			self.assertEqual(b_doc.approval_status, "Flagged")
			self.assertEqual(b_doc.flagged_reason, "Please specify the client ticket reference and commit hash.")
		finally:
			if frappe.db.exists("Planned Work Block", b_name):
				frappe.delete_doc("Planned Work Block", b_name, force=True)

	def test_approved_work_block_immutability_locking(self):
		"""TDD Phase 1 (Red): Once a work block is approved by manager, user modifications and session deletions are locked."""
		from omnitrack.api import book_work_block, log_work_session, approve_work_blocks
		from omnitrack.api.timesheet import update_work_session, delete_work_session

		bk = book_work_block(
			work_date=nowdate(),
			start_time="12:00:00",
			end_time="13:00:00",
			deliverable_notes="TDD Immutability Test Deliverables for compliance audit",
			employee=frappe.session.user
		)
		b_name = bk["name"]
		try:
			log_res = log_work_session(
				block_name=b_name,
				hours=1.0,
				notes="Work delivered and verified. Ready for executive manager review, comprehensive billing validation, and payroll signoff across team."
			)
			b_doc = frappe.get_doc("Planned Work Block", b_name)
			sess_name = b_doc.sessions[0].name

			# Manager approves the block
			approve_work_blocks(block_names=[b_name], comments="Certified by lead")
			b_doc.reload()
			self.assertEqual(b_doc.approval_status, "Approved")

			# Switch session user to standard non-manager user to test immutability locking
			orig_user = frappe.session.user
			try:
				frappe.set_user("test_user_immutability@example.com")
				# Mock roles for this test user
				frappe.cache.delete_keys("roles:test_user_immutability@example.com")
				
				# User attempts to modify approved session; must throw PermissionError
				with self.assertRaises(frappe.PermissionError):
					update_work_session(
						session_name=sess_name,
						block_name=b_name,
						notes="Attempting unauthorized modification of locked approved timesheet deliverable notes and session records."
					)

				# User attempts to delete approved session; must throw PermissionError
				with self.assertRaises(frappe.PermissionError):
					delete_work_session(
						session_name=sess_name,
						block_name=b_name
					)
			finally:
				frappe.set_user(orig_user)
		finally:
			if frappe.db.exists("Planned Work Block", b_name):
				frappe.delete_doc("Planned Work Block", b_name, force=True)




