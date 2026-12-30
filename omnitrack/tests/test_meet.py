# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

from datetime import datetime, time, timedelta
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import now_datetime, nowdate
from omnitrack.api import meet, meet_attendance, virtual_room
from omnitrack.api.workstation import get_workstation_data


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
		self.orig_link_hosts = settings.virtual_room_link_hosts
		frappe.db.set_single_value("OmniTrack Settings", "virtual_room_link_hosts", "")
		self.orig_presets = getattr(settings, "meet_preset_durations", None)
		self.orig_lead = getattr(settings, "meet_reminder_lead_mins", None)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.set_single_value("OmniTrack Settings", "virtual_room_name", self.orig_room_name)
		frappe.db.set_single_value("OmniTrack Settings", "virtual_room_url", self.orig_room_url)
		frappe.db.set_single_value("OmniTrack Settings", "virtual_room_link_hosts", self.orig_link_hosts)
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
			comp = frappe.get_doc({"doctype": "Company", "company_name": f"MeetTestCo-{suffix}", "abbr": f"MT{suffix[:3].upper()}", "default_currency": "INR", "country": "India"}).insert(ignore_permissions=True)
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

		frappe.db.set_single_value(
			"OmniTrack Settings", "virtual_room_link_hosts", "zoom.us\nteams.microsoft.com\nwebex.com"
		)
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
		# Without a shared project, only someone with access to the invitee can plan their time
		u1 = self._ensure_user("meet_sched_u1@example.com", "Sched", "One", roles=["OmniTrack Manager", "OmniTrack User"])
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

		frappe.set_user(mgr)
		res = meet.schedule_meet(
			title="Design Review",
			work_date=target_day,
			start_time="14:00",
			duration_mins=45,
			participants=[u1, u2],
			meet_url="https://meet.google.com/design-rev",
		)
		for b in res["blocks"]:
			self.created_blocks.append(b)

		block_of = {frappe.db.get_value("Planned Work Block", b, "employee"): b for b in res["blocks"]}
		u1_block, u2_block = block_of[u1], block_of[u2]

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
		u1 = self._ensure_user("meet_da_u1@example.com", "Da", "One", roles=["OmniTrack Manager", "OmniTrack User"])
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
			meet.clean_link("https://")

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
		# and says so, with the last date it reached
		self.assertTrue(res["cut_short"])
		last = frappe.db.get_value("Planned Work Block", res["blocks"][-1], "work_date")
		self.assertIn(res["last_date"], (str(last), str(last - timedelta(days=1))))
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

	def test_series_says_when_it_stops_early(self):
		day = datetime(2027, 1, 4).date()
		for rec, days, cut in (
			("Daily", 19, False),
			("Daily", 20, True),
			("Weekly", 56, False),
			("Weekly", 70, True),
		):
			dates, cut_short = meet._expand_occurrence_dates(day, rec, day + timedelta(days=days))
			self.assertEqual(cut_short, cut, (rec, days, len(dates)))
		self.assertEqual(meet._expand_occurrence_dates(day, None, None), ([day], False))

	def test_cannot_plan_a_colleagues_time_without_a_shared_project(self):
		u1 = self._ensure_user("meet_peer_u1@example.com", "Peer", "One")
		u2 = self._ensure_user("meet_peer_u2@example.com", "Peer", "Two")
		day = (now_datetime() + timedelta(days=1)).strftime("%Y-%m-%d")
		frappe.set_user(u1)
		with self.assertRaises(frappe.PermissionError):
			meet.schedule_meet(title="Surprise", work_date=day, start_time="10:00", duration_mins=30, participants=[u2])
		self.assertFalse(frappe.db.exists("Planned Work Block", {"employee": u2}))

	def _meet_block(self, user, day, start, end, title="Slot"):
		block = frappe.get_doc({
			"doctype": "Planned Work Block",
			"employee": user,
			"work_date": day,
			"start_time": start,
			"end_time": end,
			"task_nature": "Work",
			"work_item_label": title,
			"meet_join_url": "https://meet.google.com/abc-defg-hij",
			"meet_series_id": frappe.generate_hash(length=10),
			"meet_participants": [{"user": user, "rsvp_status": "Accepted"}],
		})
		block.flags.ignore_past_block_lock = True
		block.insert(ignore_permissions=True)
		self.created_blocks.append(block.name)
		return block.name

	def test_ended_meets_do_not_crowd_out_the_next_one(self):
		u1 = self._ensure_user("meet_up_u1@example.com", "Up", "One")
		day = (now_datetime() + timedelta(days=1)).date()
		for i in range(meet.UPCOMING_LIMIT + 1):
			self._meet_block(u1, day, f"08:{i:02d}:00", f"08:{i + 1:02d}:00")
		running = self._meet_block(u1, day - timedelta(days=1), "23:30:00", "12:30:00", "Runs past midnight")
		upcoming = self._meet_block(u1, day, "15:00:00", "15:30:00", "Afternoon")
		with patch.object(meet, "now_datetime", return_value=datetime.combine(day, time(12, 0))):
			meets = meet.get_meets_for_user(u1)
		self.assertEqual(
			[(r["name"], r["has_started"]) for r in meets["upcoming_meets"]], [(running, True), (upcoming, False)]
		)
		self.assertEqual(len(meets["ended_meets"]), meet.UPCOMING_LIMIT)

	def test_an_ended_meet_is_still_offered_for_cross_filing(self):
		mgr = self._ensure_user("meet_cf_mgr@example.com", "Cf", "Mgr", roles=["OmniTrack Manager", "OmniTrack User"])
		u1 = self._ensure_user("meet_cf_u1@example.com", "Cf", "One")
		day = (now_datetime() - timedelta(days=1)).date()
		theirs = self._meet_block(u1, day, "10:00:00", "10:30:00")
		mine = self._meet_block(mgr, day, "10:00:00", "10:30:00")
		doc = frappe.get_doc("Planned Work Block", mine)
		doc.append("meet_participants", {"user": u1, "rsvp_status": "Accepted", "linked_block": theirs})
		doc.flags.ignore_past_block_lock = True
		doc.save(ignore_permissions=True)
		# Logging their own time must not take the Meet away from the organiser
		frappe.db.set_value("Planned Work Block", mine, "status", "Completed")
		frappe.set_user(mgr)
		# As the screen does it: take the Meet from the list, file its own times
		row = next(r for r in meet.get_meets_for_user(mgr)["ended_meets"] if r["name"] == mine)
		self.assertTrue(row["has_ended"])
		with patch.object(meet, "refresh_after_logging"):
			res = meet.cross_file_meet_session(
				mine, row["start_time"], row["end_time"], "Agreed the plan", target_users=[u1]
			)
		self.assertEqual(res["updated_blocks"], [theirs])
		self.assertEqual(frappe.db.get_value("Planned Work Block", theirs, "approval_status"), "Pending Approval")

	def test_reminder_reaches_a_meet_just_after_midnight(self):
		u1 = self._ensure_user("meet_mid_u1@example.com", "Mid", "One")
		day = (now_datetime() + timedelta(days=2)).date()
		block = self._meet_block(u1, day, "00:03:00", "00:30:00")
		before = datetime.combine(day - timedelta(days=1), time(23, 58))
		frappe.cache().delete_value(f"{meet.REMINDER_SENT_PREFIX}{block}")
		with patch.object(meet, "dispatch_block_notification") as notify:
			meet.send_upcoming_meet_reminders(test_now=before)
		self.assertIn(block, [c.kwargs["block_name"] for c in notify.call_args_list])

	def test_cross_filed_overnight_meet_is_kept_on_both_days(self):
		mgr = self._ensure_user("meet_nt_mgr@example.com", "Nt", "Mgr", roles=["OmniTrack Manager", "OmniTrack User"])
		u1 = self._ensure_user("meet_nt_u1@example.com", "Nt", "One")
		day = (now_datetime() - timedelta(days=3)).date()
		block = self._meet_block(u1, day, "23:30:00", "00:30:00")
		frappe.db.set_value("OmniTrack Meet Participant", {"parent": block, "user": u1}, "linked_block", block)
		frappe.set_user(mgr)
		with patch.object(meet, "refresh_after_logging") as refresh:
			meet.cross_file_meet_session(block, "23:30", "00:30", "Night release call", target_users=[u1])
			# Filing it twice must not log it twice
			with self.assertRaises(frappe.ValidationError):
				meet.cross_file_meet_session(block, "23:30", "00:30", "Night release call", target_users=[u1])
		rows = frappe.get_all(
			"OmniTrack Work Session", filters={"parent": block}, fields=["session_date", "hours"], order_by="session_date"
		)
		self.assertEqual([(r.session_date, r.hours) for r in rows], [(day, 0.5), (day + timedelta(days=1), 0.5)])
		self.assertEqual(refresh.call_count, 1)

	def test_every_meet_link_follows_the_room_link_rule(self):
		u1 = self._ensure_user("meet_rule_u1@example.com", "Rule", "One")
		cust = self._make_customer("rule1")
		prj = self._make_project("rule1", customer=cust)
		bad, zoom = "https://meet.google.com.evil.com/abc", "https://us02web.zoom.us/j/1"
		day = (now_datetime() + timedelta(days=2)).strftime("%Y-%m-%d")

		# Refused where it is typed
		frappe.set_user(u1)
		for link in (bad, "http://meet.google.com/abc", zoom):
			with self.assertRaises(frappe.ValidationError, msg=link):
				meet.save_personal_meet_url(link)
			with self.assertRaises(frappe.ValidationError, msg=link):
				meet.preview_meet_link(custom_url=link)
			with self.assertRaises(frappe.ValidationError, msg=link):
				meet.schedule_meet(title="Bad link", work_date=day, start_time="10:00", duration_mins=30, meet_url=link)
		frappe.set_user("Administrator")
		ws = frappe.get_doc({
			"doctype": "OmniTrack Workspace", "workspace_name": "Meet Rule Workspace", "subdomain": "meet-rule-ws",
			"linked_customer": cust, "meeting_lines": [{"label": "Line", "join_url": zoom, "is_default": 1}],
		})
		with self.assertRaises(frappe.ValidationError):
			ws.insert(ignore_permissions=True)
		settings = frappe.get_doc("OmniTrack Settings")
		settings.append("project_timesheet_policies", {"project": prj, "meeting_url": zoom})
		with self.assertRaises(frappe.ValidationError):
			settings.save()

		# Saved before the rule: skipped at every level, never handed out
		ws.meeting_lines[0].join_url = "https://meet.google.com/rule-line"
		ws.insert(ignore_permissions=True)
		self.created_workspaces.append(ws.name)
		frappe.db.set_value("OmniTrack Meeting Line", ws.meeting_lines[0].name, "join_url", bad)
		pol = frappe.get_doc({
			"doctype": "OmniTrack Project Policy", "parent": "OmniTrack Settings", "parenttype": "OmniTrack Settings",
			"parentfield": "project_timesheet_policies", "project": prj, "meeting_url": bad,
		}).insert(ignore_permissions=True)
		self.created_policies.append(pol.name)
		frappe.db.set_default("omnitrack_personal_meet_url", bad, parent=u1)
		frappe.db.set_single_value("OmniTrack Settings", "virtual_room_url", bad)
		frappe.clear_cache(doctype="OmniTrack Settings")
		self.assertEqual(meet.resolve_meet_link(project=prj, organizer=u1)["url"], "")
		self.assertEqual(virtual_room.get_virtual_room_payload(u1)["personal_meet_url"], "")

		# and an old line does not stop an admin from saving something else
		frappe.get_doc("OmniTrack Workspace", ws.name).save()
		frappe.get_doc("OmniTrack Settings").save()
		# but changing the allowed sites checks them again
		settings = frappe.get_doc("OmniTrack Settings")
		settings.update({"virtual_room_link_hosts": "zoom.us", "virtual_room_url": ""})
		with self.assertRaises(frappe.ValidationError):
			settings.save()

		# Once the site is allowed, the same link works everywhere
		frappe.db.set_single_value("OmniTrack Settings", "virtual_room_link_hosts", "zoom.us")
		frappe.db.set_value("OmniTrack Meeting Line", ws.meeting_lines[0].name, "join_url", zoom)
		self.assertEqual(meet.resolve_meet_link(project=prj, organizer=u1)["url"], zoom)

		# A client's bad default line gives way to their next good one
		frappe.db.set_value("OmniTrack Meeting Line", ws.meeting_lines[0].name, "join_url", bad)
		ws.reload()
		good = "https://meet.google.com/rule-second"
		ws.append("meeting_lines", {"label": "Second", "join_url": good})
		ws.save()
		self.assertEqual(meet.resolve_meet_link(project=prj, organizer=u1)["url"], good)

	def test_an_old_link_on_a_meet_is_not_offered(self):
		u1 = self._ensure_user("meet_old_u1@example.com", "Old", "One")
		day = (now_datetime() + timedelta(days=1)).date()
		block = self._meet_block(u1, day, "10:00:00", "10:30:00")
		frappe.db.set_value("Planned Work Block", block, "meet_join_url", "https://example.com/room")
		row = next(r for r in meet.get_meets_for_user(u1)["upcoming_meets"] if r["name"] == block)
		self.assertEqual(row["meet_join_url"], "")
		frappe.set_user(u1)
		mine = next(b for b in get_workstation_data()["work_blocks"] if b["name"] == block)
		self.assertEqual(mine["meet_join_url"], "")
		frappe.set_user("Administrator")
		frappe.cache().delete_value(f"{meet.REMINDER_SENT_PREFIX}{block}")
		with patch.object(meet, "dispatch_block_notification") as notify:
			meet.send_upcoming_meet_reminders(test_now=datetime.combine(day, time(9, 55)))
		messages = [c.kwargs["message"] for c in notify.call_args_list if c.kwargs["block_name"] == block]
		self.assertEqual(messages, ["Starts at 10:00"])

	def test_timezone_defaults_to_the_sites(self):
		day = (now_datetime() + timedelta(days=1)).strftime("%Y-%m-%d")
		with patch.object(meet, "get_system_timezone", return_value="America/New_York"):
			res = meet.schedule_meet(title="Site time", work_date=day, start_time="10:00", duration_mins=30)
		self.created_blocks.extend(res["blocks"])
		block = frappe.get_doc("Planned Work Block", res["blocks"][0])
		self.assertEqual((str(block.start_time), block.meet_timezone), ("10:00:00", "America/New_York"))
		# A block with no zone of its own uses the site's, so the field names no country
		self.assertFalse(frappe.get_meta("Planned Work Block").get_field("meet_timezone").default)

	def test_only_the_link_preview_answers_a_get(self):
		# Changes the setting, so POST only
		allowed = frappe.allowed_http_methods_for_whitelisted_func
		here = [fn for fn in allowed if fn.__module__ in (meet.__name__, meet_attendance.__name__)]
		self.assertGreaterEqual(len(here), 8)
		for fn in here:
			if fn.__name__ != "preview_meet_link":
				self.assertEqual(allowed[fn], ["POST"], fn.__name__)
