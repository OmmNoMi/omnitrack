# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

from datetime import datetime, time, timedelta
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import now_datetime, nowdate
from omnitrack.api import meet


class TestMeet(FrappeTestCase):
	def setUp(self):
		super().setUp()
		self.created_blocks = []
		self.created_users = []
		self.created_projects = []
		self.created_customers = []
		self.created_contacts = []
		self.created_policies = []
		self.created_workspaces = []
		self.created_companies = []
		self.orig_user = frappe.session.user
		frappe.set_user("Administrator")
		settings = frappe.get_doc("OmniTrack Settings")
		self.orig_room_name = settings.virtual_room_name
		self.orig_room_url = settings.virtual_room_url
		self.orig_presets = getattr(settings, "meet_preset_durations", None)
		self.orig_lead = getattr(settings, "meet_reminder_lead_mins", None)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.set_single_value("OmniTrack Settings", "virtual_room_name", self.orig_room_name)
		frappe.db.set_single_value("OmniTrack Settings", "virtual_room_url", self.orig_room_url)
		if self.orig_presets is not None:
			frappe.db.set_single_value("OmniTrack Settings", "meet_preset_durations", self.orig_presets)
		if self.orig_lead is not None:
			frappe.db.set_single_value("OmniTrack Settings", "meet_reminder_lead_mins", self.orig_lead)
		for p in self.created_policies:
			if frappe.db.exists("OmniTrack Project Policy", p):
				frappe.delete_doc("OmniTrack Project Policy", p, force=1, ignore_permissions=True)
		frappe.clear_cache(doctype="OmniTrack Settings")

		for bname in self.created_blocks:
			if frappe.db.exists("Planned Work Block", bname):
				frappe.db.set_value("Planned Work Block", bname, "paired_block", None, update_modified=False)
		for bname in self.created_blocks:
			if frappe.db.exists("Planned Work Block", bname):
				doc = frappe.get_doc("Planned Work Block", bname)
				if doc.sessions:
					doc.sessions = []
					doc.flags.ignore_links = True
					doc.flags.ignore_past_block_lock = True
					doc.save(ignore_permissions=True)
				frappe.delete_doc("Planned Work Block", bname, force=1, ignore_permissions=True)

		for ws in self.created_workspaces:
			if frappe.db.exists("OmniTrack Workspace", ws):
				frappe.delete_doc("OmniTrack Workspace", ws, force=1, ignore_permissions=True)
		for prj in self.created_projects:
			if frappe.db.exists("Project", prj):
				frappe.delete_doc("Project", prj, force=1, ignore_permissions=True)
		for c in self.created_contacts:
			if frappe.db.exists("Contact", c):
				frappe.delete_doc("Contact", c, force=1, ignore_permissions=True)
		for cust in self.created_customers:
			if frappe.db.exists("Customer", cust):
				frappe.delete_doc("Customer", cust, force=1, ignore_permissions=True)
		for comp in self.created_companies:
			if frappe.db.exists("Company", comp):
				frappe.delete_doc("Company", comp, force=1, ignore_permissions=True)
		for email in self.created_users:
			frappe.db.set_default("omnitrack_personal_meet_url", "", parent=email)
			frappe.db.set_default("omnitrack_personal_meet_dial_in", "", parent=email)
			if frappe.db.exists("User", email):
				frappe.delete_doc("User", email, force=1, ignore_permissions=True)

		frappe.db.commit()
		frappe.set_user(self.orig_user)
		super().tearDown()

	def _ensure_user(self, email, first_name="Meet", last_name="Tester", roles=None):
		if not frappe.db.exists("User", email):
			user_doc = frappe.get_doc({
				"doctype": "User",
				"email": email,
				"first_name": first_name,
				"last_name": last_name,
				"enabled": 1,
				"user_type": "System User",
			}).insert(ignore_permissions=True)
			for r in (roles or ["OmniTrack User"]):
				if frappe.db.exists("Role", r):
					user_doc.add_roles(r)
			self.created_users.append(email)
		return email

	def _make_project(self, suffix, customer=None):
		company = frappe.db.get_value("Company", {}, "name")
		if not company:
			comp = frappe.get_doc({"doctype": "Company", "company_name": f"MeetTestCo-{suffix}", "abbr": f"MT{suffix[:3].upper()}", "default_currency": "INR"}).insert(ignore_permissions=True)
			company = comp.name
			self.created_companies.append(company)
		prj = frappe.get_doc({
			"doctype": "Project",
			"project_name": f"Meet-Proj-{suffix}",
			"company": company,
			"customer": customer,
			"status": "Open",
		}).insert(ignore_permissions=True)
		self.created_projects.append(prj.name)
		return prj.name

	def _make_customer(self, suffix):
		cust = frappe.get_doc({
			"doctype": "Customer",
			"customer_name": f"Meet Cust {suffix}",
			"customer_type": "Company",
		}).insert(ignore_permissions=True)
		self.created_customers.append(cust.name)
		return cust.name

	def test_provider_detection_and_link_hierarchy(self):
		self.assertEqual(meet.detect_meet_provider("https://meet.google.com/abc-defg-hij"), "Google Meet")
		self.assertEqual(meet.detect_meet_provider("https://us02web.zoom.us/j/123456"), "Zoom")
		self.assertEqual(meet.detect_meet_provider("https://teams.microsoft.com/l/meetup-join/1"), "Microsoft Teams")
		self.assertEqual(meet.detect_meet_provider("https://company.webex.com/meet/demo"), "Webex")
		self.assertEqual(meet.detect_meet_provider("https://jitsi.example.org/room"), "Meet Link")
		self.assertEqual(meet.detect_meet_provider(""), "")

		u1 = self._ensure_user("meet_hier_u1@example.com", "Hier", "One")
		cust = self._make_customer("hier1")
		prj = self._make_project("hier1", customer=cust)

		# Level 5: Team default
		frappe.db.set_single_value("OmniTrack Settings", "virtual_room_url", "https://meet.google.com/team-default")
		frappe.clear_cache(doctype="OmniTrack Settings")
		res = meet.resolve_meet_link(project=prj, organizer=u1)
		self.assertEqual(res["url"], "https://meet.google.com/team-default")
		self.assertEqual(res["source_label"], "Team default")

		# Level 4: Personal link overrides Team default
		frappe.set_user(u1)
		meet.save_personal_meet_url("https://us02web.zoom.us/j/999", "PIN 1122")
		frappe.set_user("Administrator")
		res = meet.resolve_meet_link(project=prj, organizer=u1)
		self.assertEqual(res["url"], "https://us02web.zoom.us/j/999")
		self.assertEqual(res["provider"], "Zoom")
		self.assertEqual(res["source_label"], "Personal Meet link")

		# Level 3: Workspace meeting line overrides Personal link
		ws = frappe.get_doc({
			"doctype": "OmniTrack Workspace",
			"workspace_name": "Meet Test Workspace",
			"subdomain": "meet-test-ws",
			"linked_customer": cust,
			"meeting_lines": [{"label": "Client Line", "join_url": "https://teams.microsoft.com/l/meetup-join/ws", "dial_in": "ext 44", "is_default": 1}],
		}).insert(ignore_permissions=True)
		self.created_workspaces.append(ws.name)
		res = meet.resolve_meet_link(project=prj, organizer=u1)
		self.assertEqual(res["url"], "https://teams.microsoft.com/l/meetup-join/ws")
		self.assertEqual(res["provider"], "Microsoft Teams")
		self.assertIn("Client Line", res["source_label"])

		# Level 2: Project Policy overrides Workspace line
		pol = frappe.get_doc({
			"doctype": "OmniTrack Project Policy",
			"parent": "OmniTrack Settings",
			"parenttype": "OmniTrack Settings",
			"parentfield": "project_timesheet_policies",
			"project": prj,
			"meeting_url": "https://company.webex.com/meet/proj",
			"meeting_dial_in": "9988",
		}).insert(ignore_permissions=True)
		self.created_policies.append(pol.name)
		frappe.clear_cache(doctype="OmniTrack Settings")
		res = meet.resolve_meet_link(project=prj, organizer=u1)
		self.assertEqual(res["url"], "https://company.webex.com/meet/proj")
		self.assertEqual(res["provider"], "Webex")
		self.assertIn("Project line", res["source_label"])

		# Level 1: Custom URL overrides everything
		res = meet.resolve_meet_link(project=prj, organizer=u1, custom_url="https://meet.google.com/custom-one")
		self.assertEqual(res["url"], "https://meet.google.com/custom-one")
		self.assertEqual(res["source_label"], "Custom link")

		# Empty at all levels -> honest Not configured
		frappe.db.set_single_value("OmniTrack Settings", "virtual_room_url", "")
		frappe.clear_cache(doctype="OmniTrack Settings")
		u2 = self._ensure_user("meet_hier_u2@example.com", "Hier", "Two")
		res = meet.resolve_meet_link(organizer=u2)
		self.assertEqual(res["url"], "")
		self.assertEqual(res["source_label"], "No Meet link configured")

	def test_schedule_meet_recurrence_and_external_contacts(self):
		u1 = self._ensure_user("meet_sched_u1@example.com", "Sched", "One")
		u2 = self._ensure_user("meet_sched_u2@example.com", "Sched", "Two")
		contact = frappe.get_doc({
			"doctype": "Contact",
			"first_name": "Client",
			"last_name": "Guest",
			"email_ids": [{"email_id": "client_ext@example.org", "is_primary": 1}],
		}).insert(ignore_permissions=True)
		self.created_contacts.append(contact.name)
		frappe.set_user(u1)

		start_day = (now_datetime() + timedelta(days=1)).strftime("%Y-%m-%d")
		until_day = (now_datetime() + timedelta(days=15)).strftime("%Y-%m-%d")

		res = meet.schedule_meet(
			title="Weekly Client Sync",
			work_date=start_day,
			start_time="11:00",
			duration_mins=30,
			participants=[u2],
			external_contacts=[contact.name],
			agenda="Review sprint milestones",
			meet_url="https://meet.google.com/weekly-sync",
			timezone="Asia/Kolkata",
			recurrence="Weekly",
			repeat_until=until_day,
		)
		for b in res["blocks"]:
			self.created_blocks.append(b)

		# 3 weekly occurrences (day 1, day 8, day 15) * 2 internal users = 6 blocks (0 blocks for external contact)
		self.assertEqual(res["occurrence_count"], 3)
		self.assertEqual(len(res["blocks"]), 6)

		first_doc = frappe.get_doc("Planned Work Block", res["blocks"][0])
		self.assertEqual(first_doc.meet_join_url, "https://meet.google.com/weekly-sync")
		self.assertEqual(first_doc.meet_agenda, "Review sprint milestones")
		self.assertEqual(first_doc.meet_recurrence, "Weekly")
		self.assertEqual(first_doc.meet_series_id, res["series_id"])
		ext_rows = [r for r in first_doc.meet_participants if r.contact]
		self.assertEqual(len(ext_rows), 1)
		self.assertEqual(ext_rows[0].contact, contact.name)

	def test_rsvp_and_cross_file_permissions(self):
		mgr = self._ensure_user("meet_cf_mgr@example.com", "Cf", "Mgr", roles=["OmniTrack Manager", "OmniTrack User"])
		u1 = self._ensure_user("meet_cf_u1@example.com", "Cf", "One")
		u2 = self._ensure_user("meet_cf_u2@example.com", "Cf", "Two")
		target_day = (now_datetime() + timedelta(days=1)).strftime("%Y-%m-%d")

		frappe.set_user(u1)
		res = meet.schedule_meet(
			title="Design Review",
			work_date=target_day,
			start_time="14:00",
			duration_mins=45,
			participants=[u2],
			meet_url="https://meet.google.com/design-rev",
		)
		for b in res["blocks"]:
			self.created_blocks.append(b)

		u1_block = res["blocks"][0]
		u2_block = res["blocks"][1]

		# u2 can RSVP Accepted, and Declined cancels u2's own block with valid cancel_reason while keeping u1's Planned
		frappe.set_user(u2)
		rsvp_res = meet.rsvp_meet(u2_block, "Accepted")
		self.assertEqual(rsvp_res["rsvp_status"], "Accepted")
		meet.rsvp_meet(u2_block, "Declined")
		self.assertEqual(frappe.db.get_value("Planned Work Block", u2_block, "status"), "Cancelled")
		self.assertEqual(frappe.db.get_value("Planned Work Block", u2_block, "cancel_reason"), "Meeting Cancelled")
		self.assertEqual(frappe.db.get_value("Planned Work Block", u1_block, "status"), "Planned")

		# Non-participant u3 cannot RSVP on u1's block
		u3 = self._ensure_user("meet_cf_u3@example.com", "Cf", "Three")
		frappe.set_user(u3)
		with self.assertRaises(frappe.PermissionError):
			meet.rsvp_meet(u1_block, "Declined")

		# Move Meet to yesterday so a completed work session can be cross-filed (no future sessions)
		yesterday = (now_datetime() - timedelta(days=1)).strftime("%Y-%m-%d")
		for b in (u1_block, u2_block):
			frappe.db.set_value("Planned Work Block", b, "work_date", yesterday, update_modified=False)

		# u2 cannot cross-file for u1 (no manager access)
		frappe.set_user(u2)
		with self.assertRaises(frappe.PermissionError):
			meet.cross_file_meet_session(u2_block, "14:00", "14:45", "Design sync write-up", target_users=[u1])

		# Cancelled/Declined block cannot be cross-filed onto
		frappe.set_user(mgr)
		with self.assertRaises(frappe.ValidationError):
			meet.cross_file_meet_session(u1_block, "14:00", "14:45", "Should fail on cancelled", target_users=[u2])

		# u2 re-accepts -> block restored to Planned, then Manager can cross-file at Pending Approval
		frappe.set_user(u2)
		meet.rsvp_meet(u2_block, "Accepted")
		frappe.set_user(mgr)
		cf_res = meet.cross_file_meet_session(u1_block, "14:00", "14:45", "Joined design review", target_users=[u2])
		self.assertIn(u2_block, cf_res["updated_blocks"])
		cf_doc = frappe.get_doc("Planned Work Block", u2_block)
		self.assertIsNone(cf_doc.approved_by)
		self.assertEqual(cf_doc.approval_status, "Pending Approval")
		self.assertEqual(cf_doc.deliverable_notes, "Joined design review")

		# Duplicate cross-file on same time slot is refused
		with self.assertRaises(frappe.ValidationError):
			meet.cross_file_meet_session(u1_block, "14:00", "14:45", "Duplicate slot", target_users=[u2])

		# Approved block cannot be reopened/appended via cross-file
		frappe.db.set_value("Planned Work Block", u2_block, "approval_status", "Approved", update_modified=False)
		with self.assertRaises(frappe.ValidationError):
			meet.cross_file_meet_session(u1_block, "15:00", "15:30", "Reopen approved", target_users=[u2])

	def test_decline_then_accept_and_organizer_cannot_decline(self):
		u1 = self._ensure_user("meet_da_u1@example.com", "Da", "One")
		u2 = self._ensure_user("meet_da_u2@example.com", "Da", "Two")
		target_day = (now_datetime() + timedelta(days=1)).strftime("%Y-%m-%d")

		frappe.set_user(u1)
		res = meet.schedule_meet(
			title="Sync DA",
			work_date=target_day,
			start_time="11:00",
			duration_mins=30,
			participants=[u2],
			meet_url="https://meet.google.com/sync-da",
		)
		for b in res["blocks"]:
			self.created_blocks.append(b)
		u1_block, u2_block = res["blocks"][0], res["blocks"][1]

		# Organizer cannot decline their own Meet
		with self.assertRaises(frappe.ValidationError):
			meet.rsvp_meet(u1_block, "Declined")

		# Participant declines -> Cancelled; then Accepts -> restored to Planned
		frappe.set_user(u2)
		meet.rsvp_meet(u2_block, "Declined")
		self.assertEqual(frappe.db.get_value("Planned Work Block", u2_block, "status"), "Cancelled")
		meet.rsvp_meet(u2_block, "Accepted")
		self.assertEqual(frappe.db.get_value("Planned Work Block", u2_block, "status"), "Planned")

	def test_invitees_not_assigned_to_task(self):
		u1 = self._ensure_user("meet_task_u1@example.com", "Task", "One", roles=["OmniTrack Manager", "OmniTrack User", "Projects User"])
		u2 = self._ensure_user("meet_task_u2@example.com", "Task", "Two", roles=["OmniTrack User", "Projects User"])
		prj = self._make_project("taskassign")
		task = frappe.get_doc({
			"doctype": "Task",
			"subject": "Meet Linked Task",
			"project": prj,
			"status": "Open",
		}).insert(ignore_permissions=True)
		target_day = (now_datetime() + timedelta(days=1)).strftime("%Y-%m-%d")

		try:
			frappe.set_user(u1)
			res = meet.schedule_meet(
				title="Task Sync",
				work_date=target_day,
				start_time="12:00",
				duration_mins=30,
				project=prj,
				task=task.name,
				participants=[u2],
				meet_url="https://meet.google.com/task-sync",
			)
			for b in res["blocks"]:
				self.created_blocks.append(b)
			u2_block = frappe.get_doc("Planned Work Block", res["blocks"][1])
			self.assertIsNone(u2_block.task)
			assignees = frappe.db.get_value("Task", task.name, "_assign") or "[]"
			self.assertNotIn(u2, assignees)
		finally:
			frappe.set_user("Administrator")
			if frappe.db.exists("Task", task.name):
				frappe.delete_doc("Task", task.name, force=1, ignore_permissions=True)

	def test_timezone_recurrence_and_url_guards(self):
		u1 = self._ensure_user("meet_tz_u1@example.com", "Tz", "One")
		frappe.set_user(u1)
		start_day = (now_datetime() + timedelta(days=2)).strftime("%Y-%m-%d")
		bad_until = (now_datetime() + timedelta(days=1)).strftime("%Y-%m-%d")

		# Malformed URL without host rejected
		with self.assertRaises(frappe.ValidationError):
			meet._validate_url("https://")

		# repeat_until before start_date rejected
		with self.assertRaises(frappe.ValidationError):
			meet.schedule_meet(
				title="Bad Recurrence",
				work_date=start_day,
				start_time="10:00",
				duration_mins=30,
				recurrence="Daily",
				repeat_until=bad_until,
			)

		# Daily recurrence over 90 days is capped at 20 occurrences
		far_until = (now_datetime() + timedelta(days=90)).strftime("%Y-%m-%d")
		res = meet.schedule_meet(
			title="Capped Daily",
			work_date=start_day,
			start_time="10:00",
			duration_mins=30,
			timezone="America/New_York",
			recurrence="Daily",
			repeat_until=far_until,
		)
		for b in res["blocks"]:
			self.created_blocks.append(b)
		self.assertEqual(res["occurrence_count"], 20)
		first_doc = frappe.get_doc("Planned Work Block", res["blocks"][0])
		# Stored in site timezone (not literal 10:00:00 NY time)
		self.assertNotEqual(str(first_doc.start_time)[:5], "10:00")

	def test_guest_and_client_blocked(self):
		client = self._ensure_user("meet_client@example.com", "Client", "User", roles=["OmniTrack Client"])
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			meet.preview_meet_link()
		with self.assertRaises(frappe.PermissionError):
			meet.schedule_meet("Hack", nowdate(), "10:00")
		frappe.set_user(client)
		with self.assertRaises(frappe.PermissionError):
			meet.preview_meet_link()
		with self.assertRaises(frappe.PermissionError):
			meet.schedule_meet("Client Hack", nowdate(), "10:00")

	def test_upcoming_meet_reminders_dispatch(self):
		u1 = self._ensure_user("meet_rem_u1@example.com", "Rem", "One")
		frappe.set_user(u1)
		tomorrow = (now_datetime() + timedelta(days=1)).date()
		test_now = datetime.combine(tomorrow, time(10, 0, 0))
		res = meet.schedule_meet(
			title="Standup Reminder",
			work_date=tomorrow.strftime("%Y-%m-%d"),
			start_time="10:05",
			duration_mins=15,
			meet_url="https://meet.google.com/standup-rem",
		)
		for b in res["blocks"]:
			self.created_blocks.append(b)
		bname = res["blocks"][0]
		frappe.cache().delete_value(f"{meet.REMINDER_SENT_PREFIX}{bname}")

		frappe.set_user("Administrator")
		with patch("omnitrack.api.meet.dispatch_block_notification") as mock_notify:
			sent = meet.send_upcoming_meet_reminders(test_now=test_now)
			self.assertGreaterEqual(sent, 1)
			self.assertTrue(mock_notify.called)
			# Second immediate call is deduplicated by Redis cache key
			mock_notify.reset_mock()
			meet.send_upcoming_meet_reminders(test_now=test_now)
			# Our block should not be notified twice
			notified_blocks = [c.kwargs.get("block_name") for c in mock_notify.call_args_list]
			self.assertNotIn(bname, notified_blocks)
