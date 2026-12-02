# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

import frappe
from frappe.tests.utils import FrappeTestCase
from omnitrack.api import virtual_room


class TestVirtualRoom(FrappeTestCase):
	def setUp(self):
		super().setUp()
		self.created_blocks = []
		self.orig_user = frappe.session.user
		frappe.set_user("Administrator")
		settings = frappe.get_doc("OmniTrack Settings")
		self.orig_room_name = settings.virtual_room_name
		self.orig_room_url = settings.virtual_room_url
		frappe.cache().delete_value(virtual_room.PRESENCE_CACHE_KEY)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.set_single_value("OmniTrack Settings", "virtual_room_name", self.orig_room_name)
		frappe.db.set_single_value("OmniTrack Settings", "virtual_room_url", self.orig_room_url)
		frappe.clear_cache(doctype="OmniTrack Settings")
		frappe.cache().delete_value(virtual_room.PRESENCE_CACHE_KEY)
		for bname in self.created_blocks:
			if frappe.db.exists("Planned Work Block", bname):
				frappe.db.set_value("Planned Work Block", bname, "paired_block", None, update_modified=False)
		for bname in self.created_blocks:
			if frappe.db.exists("Planned Work Block", bname):
				doc = frappe.get_doc("Planned Work Block", bname)
				if doc.sessions:
					doc.sessions = []
					doc.flags.ignore_links = True
					doc.save(ignore_permissions=True)
				frappe.delete_doc("Planned Work Block", bname, force=1, ignore_permissions=True)
		frappe.set_user(self.orig_user)
		super().tearDown()

	def test_settings_update_and_validation(self):
		res = virtual_room.update_virtual_room_settings(
			room_name="Team Co-Work",
			room_url="https://meet.google.com/abc-defg-hij",
		)
		self.assertEqual(res["room_name"], "Team Co-Work")
		self.assertEqual(res["room_url"], "https://meet.google.com/abc-defg-hij")
		self.assertTrue(res["can_edit"])

		with self.assertRaises(frappe.ValidationError):
			virtual_room.update_virtual_room_settings(room_url="not-a-valid-url")

		with self.assertRaises(frappe.ValidationError):
			virtual_room.update_virtual_room_settings(room_url="javascript:alert(1)")

	def test_security_and_authorization_guards(self):
		# Ensure a non-admin user cannot update Virtual Room settings
		peer_email = "huddle_peer_test@example.com"
		if not frappe.db.exists("User", peer_email):
			frappe.get_doc({
				"doctype": "User",
				"email": peer_email,
				"first_name": "Huddle",
				"last_name": "Peer",
				"send_welcome_email": 0,
			}).insert(ignore_permissions=True)

		outsider_email = "huddle_outsider_test@example.com"
		if not frappe.db.exists("User", outsider_email):
			frappe.get_doc({
				"doctype": "User",
				"email": outsider_email,
				"first_name": "Huddle",
				"last_name": "Outsider",
				"send_welcome_email": 0,
			}).insert(ignore_permissions=True)

		frappe.set_user(peer_email)
		with self.assertRaises(frappe.PermissionError):
			virtual_room.update_virtual_room_settings(room_url="https://meet.google.com/hijack")

		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			virtual_room.join_virtual_room()

		# Initiator invites peer; outsider cannot accept, extend, or end the huddle
		frappe.set_user("Administrator")
		invite = virtual_room.send_huddle_invite(
			target_users=[peer_email],
			duration_mins=15,
			topic="Security Check",
			meet_url="https://meet.google.com/sec-check-123",
		)

		frappe.set_user(outsider_email)
		with self.assertRaises(frappe.PermissionError):
			virtual_room.respond_huddle_invite(invite["huddle_id"], accept=True)

		frappe.set_user(peer_email)
		active = virtual_room.respond_huddle_invite(invite["huddle_id"], accept=True)
		self.created_blocks.append(active["block_name"])
		p_block = frappe.db.get_value("Planned Work Block", active["block_name"], "paired_block")
		if p_block:
			self.created_blocks.append(p_block)

		frappe.set_user(outsider_email)
		with self.assertRaises(frappe.PermissionError):
			virtual_room.extend_huddle(invite["huddle_id"], extra_mins=10)
		with self.assertRaises(frappe.PermissionError):
			virtual_room.end_huddle(invite["huddle_id"], save_timesheet=False)

		# Cleanly close without saving extra session
		frappe.set_user("Administrator")
		ended = virtual_room.end_huddle(invite["huddle_id"], save_timesheet=False)
		self.assertEqual(ended["status"], "ended")

	def test_presence_join_heartbeat_leave(self):
		res = virtual_room.join_virtual_room()
		self.assertTrue(res["is_in_room"])
		self.assertEqual(len(res["participants"]), 1)
		self.assertEqual(res["participants"][0]["user"], "Administrator")

		hb = virtual_room.heartbeat_virtual_room()
		self.assertTrue(hb["ok"])
		self.assertEqual(hb["count"], 1)

		after = virtual_room.leave_virtual_room()
		self.assertFalse(after["is_in_room"])
		self.assertEqual(len(after["participants"]), 0)

	def test_timed_huddle_lifecycle(self):
		# Create a temporary test user for pairing
		test_email = "huddle_peer_test@example.com"
		if not frappe.db.exists("User", test_email):
			u = frappe.get_doc({
				"doctype": "User",
				"email": test_email,
				"first_name": "Huddle",
				"last_name": "Peer",
				"send_welcome_email": 0,
			})
			u.insert(ignore_permissions=True)

		invite = virtual_room.send_huddle_invite(
			target_user=test_email,
			duration_mins=15,
			topic="API Sync",
		)
		self.assertEqual(invite["status"], "pending")
		self.assertEqual(invite["duration_mins"], 15)

		frappe.set_user(test_email)
		active = virtual_room.respond_huddle_invite(invite["huddle_id"], accept=True)
		self.assertEqual(active["status"], "active")
		self.assertTrue(active.get("block_name"))
		self.created_blocks.append(active["block_name"])

		p_block = frappe.db.get_value("Planned Work Block", active["block_name"], "paired_block")
		if p_block:
			self.created_blocks.append(p_block)

		extended = virtual_room.extend_huddle(invite["huddle_id"], extra_mins=10)
		self.assertEqual(extended["duration_mins"], 25)

		ended = virtual_room.end_huddle(invite["huddle_id"], save_timesheet=True)
		self.assertEqual(ended["status"], "ended")
		self.assertGreater(ended["actual_hours"], 0)

		block_doc = frappe.get_doc("Planned Work Block", active["block_name"])
		self.assertEqual(len(block_doc.sessions), 1)
		self.assertGreater(block_doc.sessions[0].hours, 0)
		self.assertGreater(block_doc.actual_hours, 0)
