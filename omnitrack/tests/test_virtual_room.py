# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

import time
from datetime import timedelta
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, get_datetime, get_time, getdate, now_datetime, nowdate
from omnitrack.api import meet_attendance, virtual_room


class TestVirtualRoom(FrappeTestCase):
	def setUp(self):
		super().setUp()
		self.created_blocks = []
		self.created_users = []
		self.created_huddle_ids = []
		self.orig_user = frappe.session.user
		frappe.set_user("Administrator")
		settings = frappe.get_doc("OmniTrack Settings")
		self.orig_room_name = settings.virtual_room_name
		self.orig_room_url = settings.virtual_room_url
		self.orig_link_hosts = settings.virtual_room_link_hosts
		frappe.db.set_single_value("OmniTrack Settings", "virtual_room_link_hosts", "")
		frappe.cache().delete_value(virtual_room.PRESENCE_HASH_KEY)
		# A stopwatch left running on this site makes huddle time wait for it
		self.orig_timer = frappe.db.get_default("omnitrack_active_session", "Administrator")
		frappe.defaults.clear_default("omnitrack_active_session", parent="Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")
		if self.orig_timer:
			frappe.db.set_default("omnitrack_active_session", self.orig_timer, parent="Administrator")
		frappe.db.set_single_value("OmniTrack Settings", "virtual_room_name", self.orig_room_name)
		frappe.db.set_single_value("OmniTrack Settings", "virtual_room_url", self.orig_room_url)
		frappe.db.set_single_value("OmniTrack Settings", "virtual_room_link_hosts", self.orig_link_hosts)
		frappe.clear_cache(doctype="OmniTrack Settings")
		frappe.cache().delete_value(virtual_room.PRESENCE_HASH_KEY)

		for hid in self.created_huddle_ids:
			frappe.cache().delete_value(f"{virtual_room.HUDDLE_KEY_PREFIX}{hid}")
		for u in ["Administrator", *self.created_users]:
			frappe.cache().delete_value(f"{virtual_room.USER_HUDDLE_PREFIX}{u}")
			frappe.cache().delete_value(f"{virtual_room.INVITE_KEY_PREFIX}{u}")
			frappe.cache().delete_value(f"{virtual_room.SENT_KEY_PREFIX}{u}")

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

		for email in self.created_users:
			if frappe.db.exists("User", email):
				frappe.delete_doc("User", email, force=1, ignore_permissions=True)
		frappe.db.commit()

		frappe.set_user(self.orig_user)
		super().tearDown()

	def _ensure_user(self, email, first_name="Test", last_name="User"):
		if not frappe.db.exists("User", email):
			frappe.get_doc({
				"doctype": "User",
				"email": email,
				"first_name": first_name,
				"last_name": last_name,
				"send_welcome_email": 0,
				"roles": [{"role": "OmniTrack User"}],
			}).insert(ignore_permissions=True)
		if email not in self.created_users:
			self.created_users.append(email)
		return email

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

	def test_presence_join_heartbeat_leave_and_readd(self):
		res = virtual_room.join_virtual_room()
		self.assertTrue(res["is_in_room"])
		self.assertEqual(len(res["participants"]), 1)

		# Simulate concurrent clear/expiry; heartbeat must re-add caller
		frappe.cache().hdel(virtual_room.PRESENCE_HASH_KEY, "Administrator")
		hb = virtual_room.heartbeat_virtual_room()
		self.assertTrue(hb["ok"])
		self.assertEqual(hb["count"], 1)

		after = virtual_room.leave_virtual_room()
		self.assertFalse(after["is_in_room"])
		self.assertEqual(len(after["participants"]), 0)

	def test_timed_huddle_lifecycle_and_idempotent_end(self):
		peer = self._ensure_user("huddle_peer_test@example.com", "Huddle", "Peer")
		invite = virtual_room.send_huddle_invite(
			target_users=[peer],
			duration_mins=15,
			topic="API Sync",
		)
		self.created_huddle_ids.append(invite["huddle_id"])
		self.assertEqual(invite["status"], "pending")

		frappe.set_user(peer)
		active = virtual_room.respond_huddle_invite(invite["huddle_id"], accept=True)
		self.assertEqual(active["status"], "active")
		self.created_blocks.extend(active["participant_blocks"].values())

		extended = virtual_room.extend_huddle(invite["huddle_id"], extra_mins=10)
		self.assertEqual(extended["duration_mins"], 25)

		ended = virtual_room.end_huddle(invite["huddle_id"], save_timesheet=True)
		self.assertEqual(ended["status"], "ended")
		self.assertGreater(ended["actual_hours"], 0)

		# Second end_huddle call must be idempotent (must NOT double-log sessions)
		frappe.set_user("Administrator")
		second = virtual_room.end_huddle(invite["huddle_id"], save_timesheet=True)
		self.assertTrue(second.get("already_closed"))

		block_doc = frappe.get_doc("Planned Work Block", active["block_name"])
		self.assertEqual(len(block_doc.sessions), 1)

	def test_security_expired_and_declined_guards(self):
		peer = self._ensure_user("huddle_peer_test@example.com", "Huddle", "Peer")
		decliner = self._ensure_user("huddle_decliner_test@example.com", "Huddle", "Decliner")
		outsider = self._ensure_user("huddle_outsider_test@example.com", "Huddle", "Outsider")

		frappe.set_user(peer)
		with self.assertRaises(frappe.PermissionError):
			virtual_room.update_virtual_room_settings(room_url="https://meet.google.com/hijack")

		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			virtual_room.join_virtual_room()

		frappe.set_user("Administrator")
		invite = virtual_room.send_huddle_invite(
			target_users=[peer, decliner],
			duration_mins=15,
			topic="Security Check",
			meet_url="https://meet.google.com/sec-check-123",
		)
		self.created_huddle_ids.append(invite["huddle_id"])

		# Outsider cannot accept
		frappe.set_user(outsider)
		with self.assertRaises(frappe.PermissionError):
			virtual_room.respond_huddle_invite(invite["huddle_id"], accept=True)

		# Decliner declines -> cannot extend or end later
		frappe.set_user(decliner)
		virtual_room.respond_huddle_invite(invite["huddle_id"], accept=False)
		# Re-accepting after invite consumed must fail
		with self.assertRaises(frappe.ValidationError):
			virtual_room.respond_huddle_invite(invite["huddle_id"], accept=True)

		# Peer accepts
		frappe.set_user(peer)
		active = virtual_room.respond_huddle_invite(invite["huddle_id"], accept=True)
		self.created_blocks.extend(active["participant_blocks"].values())

		# Decliner cannot extend or end the active huddle
		frappe.set_user(decliner)
		with self.assertRaises(frappe.PermissionError):
			virtual_room.extend_huddle(invite["huddle_id"], extra_mins=10)
		with self.assertRaises(frappe.PermissionError):
			virtual_room.end_huddle(invite["huddle_id"], save_timesheet=True)

		# Ending with save_timesheet=False cancels the blocks instead of leaving them In Progress
		frappe.set_user("Administrator")
		ended = virtual_room.end_huddle(invite["huddle_id"], save_timesheet=False)
		self.assertEqual(ended["status"], "ended")
		for bname in active["participant_blocks"].values():
			self.assertEqual(frappe.db.get_value("Planned Work Block", bname, "status"), "Cancelled")

	def test_close_expired_huddle_blocks_and_project_permission_and_lock(self):
		from datetime import timedelta
		from frappe.utils import now_datetime

		# 1. close_expired_huddle_blocks cancels stale empty In Progress huddle blocks >30m past end_time
		from frappe.utils import get_datetime as _get_dt
		today_str = nowdate()
		stale = frappe.get_doc({
			"doctype": "Planned Work Block",
			"employee": "Administrator",
			"work_date": today_str,
			"start_time": "10:00:00",
			"end_time": "10:15:00",
			"duration_hours": 0.25,
			"task_nature": "Work",
			"unplanned": 1,
			"status": "In Progress",
			"work_item_label": "Huddle: Stale Test",
			"deliverable_notes": "Timed Huddle (15m) with Peer",
		})
		stale.flags.ignore_past_block_lock = True
		stale.insert(ignore_permissions=True)
		self.created_blocks.append(stale.name)

		virtual_room.close_expired_huddle_blocks(now_dt=_get_dt(f"{today_str} 12:00:00"))
		self.assertEqual(frappe.db.get_value("Planned Work Block", stale.name, "status"), "Cancelled")

		# 1b. Overnight huddle (23:50 -> 00:10) must NOT be cancelled at 23:55 same night
		overnight = frappe.get_doc({
			"doctype": "Planned Work Block",
			"employee": "Administrator",
			"work_date": today_str,
			"start_time": "23:50:00",
			"end_time": "00:10:00",
			"duration_hours": 0.33,
			"task_nature": "Work",
			"unplanned": 1,
			"status": "In Progress",
			"work_item_label": "Huddle: Overnight Test",
			"deliverable_notes": "Timed Huddle (20m) with Peer",
		})
		overnight.flags.ignore_past_block_lock = True
		overnight.insert(ignore_permissions=True)
		frappe.db.set_value("Planned Work Block", overnight.name, "status", "In Progress", update_modified=False)
		self.created_blocks.append(overnight.name)
		virtual_room.close_expired_huddle_blocks(now_dt=_get_dt(f"{today_str} 23:55:00"))
		self.assertEqual(frappe.db.get_value("Planned Work Block", overnight.name, "status"), "In Progress")
		virtual_room.close_expired_huddle_blocks(now_dt=_get_dt(f"{today_str} 00:45:00") + timedelta(days=1))
		self.assertEqual(frappe.db.get_value("Planned Work Block", overnight.name, "status"), "Cancelled")

		# 2. Project permission check in send_huddle_invite rejects unpermitted project
		# Give caller OmniTrack Manager so can_access_user_data(partner, caller) passes,
		# leaving Project read permission as the sole guard that can raise PermissionError.
		partner = self._ensure_user("vr-proj-partner@example.com")
		caller = self._ensure_user("vr-proj-caller@example.com")
		frappe.get_doc("User", caller).add_roles("OmniTrack Manager")
		if frappe.db.exists("DocType", "Project"):
			proj_name = None
			p = frappe.get_doc({
				"doctype": "Project",
				"project_name": "VR Restricted Test Project",
			}).insert(ignore_permissions=True)
			proj_name = p.name
			try:
				frappe.set_user(caller)
				with self.assertRaises(frappe.PermissionError):
					virtual_room.send_huddle_invite(
						target_user=partner,
						duration_mins=15,
						topic="Restricted Project Huddle",
						project=proj_name,
					)
			finally:
				frappe.set_user("Administrator")
				if proj_name and frappe.db.exists("Project", proj_name):
					frappe.delete_doc("Project", proj_name, force=1, ignore_permissions=True)

		# 3. Lock config (site-scoped, timeout=30)
		lock = virtual_room._huddle_lock("test123")
		self.assertIn(frappe.local.site, lock.name)
		self.assertEqual(lock.timeout, 30)

	def _start_huddle(self, duration_mins=15):
		peer = self._ensure_user("huddle_peer_test@example.com", "Huddle", "Peer")
		frappe.set_user("Administrator")
		invite = virtual_room.send_huddle_invite(target_users=[peer], duration_mins=duration_mins, topic="Fix Check")
		self.created_huddle_ids.append(invite["huddle_id"])
		frappe.set_user(peer)
		active = virtual_room.respond_huddle_invite(invite["huddle_id"], accept=True)
		self.created_blocks.extend(active["participant_blocks"].values())
		return peer, active

	def _invite(self, *people, **kw):
		invite = virtual_room.send_huddle_invite(target_users=list(people), duration_mins=30, topic="Check", **kw)
		self.created_huddle_ids.append(invite["huddle_id"])
		return invite["huddle_id"]

	def test_sender_learns_who_declined(self):
		one = self._ensure_user("vr-decline-one@example.com", "One", "Person")
		two = self._ensure_user("vr-decline-two@example.com", "Two", "Person")
		hid = self._invite(one, two)
		sent = virtual_room.get_virtual_room_payload("Administrator")["sent_invite"]
		self.assertEqual((sent["status"], sent["declined_names"]), ("pending", []))

		with patch.object(virtual_room.frappe, "publish_realtime") as live:
			frappe.set_user(one)
			virtual_room.respond_huddle_invite(hid, accept=False)
		self.assertEqual([(c.args[0], c.kwargs["user"]) for c in live.call_args_list], [("omnitrack_huddle_declined", "Administrator")])
		sent = virtual_room.get_virtual_room_payload("Administrator")["sent_invite"]
		self.assertEqual((sent["status"], sent["declined_names"]), ("pending", ["One Person"]))
		self.assertIsNone(virtual_room.get_virtual_room_payload(two)["sent_invite"])

		frappe.set_user(two)
		virtual_room.respond_huddle_invite(hid, accept=False)
		self.assertEqual(virtual_room.get_virtual_room_payload("Administrator")["sent_invite"]["status"], "declined")

	def test_only_active_teammates_can_be_invited(self):
		gone = self._ensure_user("vr-disabled@example.com", "Gone", "Person")
		frappe.db.set_value("User", gone, "enabled", 0)
		portal = self._ensure_user("vr-portal@example.com", "Portal", "Person")
		frappe.db.set_value("User", portal, "user_type", "Website User")
		client = self._ensure_user("vr-client@example.com", "Client", "Person")
		for person in (gone, portal):
			with self.assertRaises(frappe.ValidationError):
				self._invite(person)
		with patch.object(virtual_room, "is_project_client", side_effect=lambda u=None: u == client), self.assertRaises(frappe.ValidationError):
			self._invite(client)

	def test_only_real_meeting_links_are_sent(self):
		peer = self._ensure_user("vr-link-peer@example.com", "Link", "Peer")
		frappe.db.set_single_value("OmniTrack Settings", "virtual_room_link_hosts", "zoom.us")
		for bad in (
			"https://", "http:///room", "javascript:alert(1)", "ftp://meet.google.com/x", "meet.google.com/abc",
			"http://meet.google.com/abc", "https://example.com/abc", "https://meet.google.com.evil.com/abc",
			"https://evilmeet.google.com/abc", "https://meet.google.com@evil.com/abc", "https://evil.com\\@meet.google.com/abc",
			"https://evil.com\\.zoom.us/abc", "https://meet.google.com:8443/abc", "https://notzoom.us/j/1", "https://[bad/abc",
		):
			with self.assertRaises(frappe.ValidationError, msg=bad):
				virtual_room.update_virtual_room_settings(room_url=bad)
			with self.assertRaises(frappe.ValidationError, msg=bad):
				self._invite(peer, meet_url=bad)

	def test_admin_allows_another_meeting_site(self):
		peer = self._ensure_user("vr-link-peer@example.com", "Link", "Peer")
		link = "https://us02web.zoom.us/j/123"
		settings = frappe.get_doc("OmniTrack Settings")
		settings.virtual_room_url = link
		with self.assertRaises(frappe.ValidationError):
			settings.save()

		settings = frappe.get_doc("OmniTrack Settings")
		settings.virtual_room_link_hosts = "https://zoom.us/"
		with self.assertRaises(frappe.ValidationError):
			settings.save()

		settings = frappe.get_doc("OmniTrack Settings")
		settings.update({"virtual_room_link_hosts": "Zoom.us\nteams.microsoft.com", "virtual_room_url": link})
		settings.save()
		self.assertEqual(virtual_room.get_virtual_room_payload()["room_url"], link)
		self.assertEqual(virtual_room._get_huddle(self._invite(peer))["meet_url"], link)

	def test_link_saved_before_the_rule_is_not_offered(self):
		peer = self._ensure_user("vr-link-peer@example.com", "Link", "Peer")
		frappe.db.set_single_value("OmniTrack Settings", "virtual_room_url", "http://example.com/room")
		self.assertEqual(virtual_room.get_virtual_room_payload()["room_url"], "")
		self.assertEqual(virtual_room._get_huddle(self._invite(peer))["meet_url"], "")
		# and it does not stop an admin from saving something else
		frappe.clear_cache(doctype="OmniTrack Settings")
		frappe.get_doc("OmniTrack Settings").save()

	def test_a_block_the_person_planned_is_not_cancelled(self):
		"""Only the room's own huddle blocks expire, not a plan that happens to be called Huddle."""
		day = nowdate()
		own = {"deliverable_notes": "Timed Huddle (15m) with Peer", "unplanned": 1}
		for label, change in {"no notes": {"deliverable_notes": ""}, "planned": {"unplanned": 0}}.items():
			doc = frappe.get_doc({
				"doctype": "Planned Work Block", "employee": "Administrator", "work_date": day,
				"start_time": "10:00:00", "end_time": "10:15:00", "duration_hours": 0.25,
				"task_nature": "Work", "status": "In Progress", "work_item_label": "Huddle: quarterly plan",
				**own, **change,
			})
			doc.flags.ignore_past_block_lock = True
			doc.insert(ignore_permissions=True)
			self.created_blocks.append(doc.name)
			frappe.db.set_value("Planned Work Block", doc.name, {"status": "In Progress", **own, **change}, update_modified=False)
			virtual_room.close_expired_huddle_blocks(now_dt=get_datetime(f"{day} 12:00:00"))
			self.assertEqual(frappe.db.get_value("Planned Work Block", doc.name, "status"), "In Progress", label)
			frappe.db.set_value("Planned Work Block", doc.name, "status", "Skipped", update_modified=False)

	def test_the_room_event_names_nobody(self):
		"""An event sent to nobody in particular reaches every desk user, project clients too."""
		with patch.object(virtual_room.frappe, "publish_realtime") as live:
			virtual_room.join_virtual_room()
			virtual_room.leave_virtual_room()
		sent = [c for c in live.call_args_list if c.args[0] == "omnitrack_virtual_room_update"]
		self.assertEqual(len(sent), 2)
		for call in sent:
			self.assertEqual(call.args[1:] or ({},), ({},))
			self.assertFalse(call.kwargs.get("message"))

	def test_actions_refuse_a_plain_link(self):
		"""Every action that changes something accepts POST only."""
		from frappe import allowed_http_methods_for_whitelisted_func as allowed

		readers = {"get_virtual_room_status"}
		here = {fn for fn in allowed if fn.__module__ == virtual_room.__name__}
		self.assertTrue(here)
		for fn in here:
			if fn.__name__ not in readers:
				self.assertEqual(allowed[fn], ["POST"], fn.__name__)

	def test_closed_tab_steps_out_and_a_reload_comes_back(self):
		joined = virtual_room.join_virtual_room()["participants"][0]["joined_at"]
		with patch.object(virtual_room, "_broadcast_room_update") as live:
			after = virtual_room.leave_virtual_room(tab_closed="1")
			live.assert_called_once_with()
			# Gone for everyone, while the page that loads next still knows to come back
			self.assertEqual((after["participants"], after["is_in_room"]), ([], True))
			virtual_room.heartbeat_virtual_room()
			self.assertEqual(live.call_count, 2)
			virtual_room.heartbeat_virtual_room()
			self.assertEqual(live.call_count, 2)
		back = virtual_room.get_virtual_room_payload()["participants"]
		self.assertEqual([p["joined_at"] for p in back], [joined])

		# The time to come back runs from the close, not from the last heartbeat, and is short
		closed = now_datetime() + timedelta(seconds=50)
		at = lambda secs: patch.object(virtual_room, "now_datetime", return_value=closed + timedelta(seconds=secs))
		with at(0):
			virtual_room.leave_virtual_room(tab_closed=1)
		with at(10):
			self.assertTrue(virtual_room.get_virtual_room_payload()["is_in_room"])
		with at(60):
			self.assertFalse(virtual_room.get_virtual_room_payload()["is_in_room"])
		# Closing a tab does not put someone in the room who was not there
		virtual_room.leave_virtual_room(tab_closed=1)
		self.assertFalse(virtual_room.get_virtual_room_payload()["is_in_room"])

	def test_no_accepting_after_the_invite_ran_out_or_the_huddle_ended(self):
		one = self._ensure_user("vr-after-one@example.com", "One", "Person")
		two = self._ensure_user("vr-after-two@example.com", "Two", "Person")
		hid = self._invite(one, two)
		frappe.set_user(one)
		self.created_blocks.extend(virtual_room.respond_huddle_invite(hid)["participant_blocks"].values())
		virtual_room.end_huddle(hid, save_timesheet=False)
		frappe.set_user(two)
		with self.assertRaisesRegex(frappe.ValidationError, "already ended"):
			virtual_room.respond_huddle_invite(hid)

		frappe.set_user("Administrator")
		hid = self._invite(two)
		frappe.cache().delete_value(f"{virtual_room.INVITE_KEY_PREFIX}{two}")  # what its two minutes do
		frappe.set_user(two)
		with self.assertRaisesRegex(frappe.ValidationError, "expired"):
			virtual_room.respond_huddle_invite(hid)
		self.assertFalse(virtual_room._get_huddle(hid)["participant_blocks"])

	def test_late_joiner_shares_the_end_and_gets_only_their_own_time(self):
		one = self._ensure_user("vr-late-one@example.com", "Early", "Person")
		two = self._ensure_user("vr-late-two@example.com", "Late", "Person")
		noon = now_datetime().replace(hour=12, minute=0, second=0, microsecond=0) - timedelta(days=1)
		hid = self._invite(one, two)
		at = lambda mins: patch.object(virtual_room, "now_datetime", return_value=noon + timedelta(minutes=mins))
		with patch.object(virtual_room, "nowdate", return_value=str(noon.date())), patch.object(virtual_room, "check_timesheet_date_permission"):
			with at(0):
				frappe.set_user(one)
				first = virtual_room.respond_huddle_invite(hid)
			with at(20):
				frappe.set_user(two)
				late = virtual_room.respond_huddle_invite(hid)
			self.created_blocks.extend(late["participant_blocks"].values())
			self.assertEqual(late["ends_at"], first["ends_at"])
			self.assertEqual(str(frappe.db.get_value("Planned Work Block", late["participant_blocks"][two], "end_time")), "12:30:00")
			with at(30):
				virtual_room.end_huddle(hid)
		hours = {u: sum(s.hours for s in frappe.get_doc("Planned Work Block", b).sessions) for u, b in late["participant_blocks"].items()}
		self.assertAlmostEqual(hours["Administrator"], 0.5, places=1)
		self.assertAlmostEqual(hours[one], 0.5, places=1)
		self.assertAlmostEqual(hours[two], 10 / 60, delta=0.01)

	def test_failed_save_keeps_the_huddle_open_for_a_retry(self):
		_peer, active = self._start_huddle()
		blocks = list(active["participant_blocks"].values())
		self.assertEqual(len(blocks), 2)
		real, calls = meet_attendance.append_session_rows, []

		def fail_on_second(*args, **kwargs):
			calls.append(1)
			if len(calls) == 2:
				raise frappe.ValidationError("overlap")
			return real(*args, **kwargs)

		frappe.db.savepoint("huddle_end")
		with patch.object(meet_attendance, "append_session_rows", side_effect=fail_on_second):
			with self.assertRaises(frappe.ValidationError):
				virtual_room.end_huddle(active["huddle_id"], save_timesheet=True)
		frappe.db.rollback(save_point="huddle_end")
		self.assertEqual(virtual_room._get_huddle(active["huddle_id"])["status"], "active")

		with patch.object(meet_attendance, "refresh_after_logging") as refresh:
			ended = virtual_room.end_huddle(active["huddle_id"], save_timesheet=True)
		self.assertFalse(ended.get("already_closed"))
		for name in blocks:
			self.assertEqual(frappe.db.count("OmniTrack Work Session", {"parent": name}), 1)
		# Task progress and the ERPNext Timesheet follow every participant's block
		self.assertEqual({c.args[0].name for c in refresh.call_args_list}, set(blocks))

	def test_date_rule_is_checked_for_the_person_ending(self):
		peer, active = self._start_huddle()
		with patch.object(virtual_room, "check_timesheet_date_permission") as check:
			virtual_room.end_huddle(active["huddle_id"], save_timesheet=True)
		self.assertEqual([c.kwargs["user"] for c in check.call_args_list], [peer])

	def test_extended_huddle_is_not_cancelled_by_the_cleanup(self):
		_peer, active = self._start_huddle(duration_mins=15)
		extended = virtual_room.extend_huddle(active["huddle_id"], extra_mins=60)
		new_end = get_datetime(extended["ends_at"])
		# Well past the first end time, still before the extended one
		virtual_room.close_expired_huddle_blocks(now_dt=new_end - timedelta(minutes=5))
		for name in active["participant_blocks"].values():
			block = frappe.db.get_value("Planned Work Block", name, ["status", "end_time"], as_dict=True)
			self.assertNotEqual(block.status, "Cancelled")
			self.assertEqual(get_time(block.end_time), new_end.time())

	def test_countdown_end_is_a_moment_not_a_wall_clock(self):
		_peer, active = self._start_huddle(duration_mins=15)
		self.assertLess(abs(active["ends_at_ms"] - (time.time() + 15 * 60) * 1000), 10000)
		extended = virtual_room.extend_huddle(active["huddle_id"], extra_mins=10)
		self.assertEqual(extended["ends_at_ms"] - active["ends_at_ms"], 10 * 60 * 1000)

	def test_huddle_over_midnight_is_kept_on_both_days(self):
		_peer, active = self._start_huddle()
		today = getdate(nowdate())
		yesterday = add_days(today, -1)
		huddle = virtual_room._get_huddle(active["huddle_id"])
		huddle["started_at"] = f"{yesterday} 23:50:00"
		virtual_room._save_huddle(huddle)
		for name in active["participant_blocks"].values():
			frappe.db.set_value("Planned Work Block", name, {"work_date": yesterday, "start_time": "23:50:00", "meet_joined_at": f"{yesterday} 23:50:00"})
		with patch.object(virtual_room, "now_datetime", return_value=get_datetime(f"{today} 00:10:00")):
			virtual_room.end_huddle(active["huddle_id"], save_timesheet=True)
		for name in active["participant_blocks"].values():
			rows = frappe.get_all(
				"OmniTrack Work Session", filters={"parent": name}, fields=["session_date", "hours"], order_by="session_date"
			)
			self.assertEqual([r.session_date for r in rows], [yesterday, today])
			self.assertAlmostEqual(sum(r.hours for r in rows), 0.34, delta=0.02)

	def test_concurrent_accept_creates_one_initiator_block(self):
		import threading

		u1 = self._ensure_user("vr-race-1@example.com")
		u2 = self._ensure_user("vr-race-2@example.com")
		frappe.set_user("Administrator")
		frappe.db.commit()  # make test users visible to worker thread DB connections

		race_invite = virtual_room.send_huddle_invite(
			target_users=[u1, u2],
			duration_mins=15,
			topic="Concurrent Race Huddle",
		)
		hid = race_invite["huddle_id"]
		self.created_huddle_ids.append(hid)
		barrier = threading.Barrier(2)
		errors = []
		site = frappe.local.site

		def _accept_worker(uid):
			frappe.init(site=site)
			frappe.connect()
			try:
				frappe.set_user(uid)
				barrier.wait(timeout=5)
				virtual_room.respond_huddle_invite(hid, accept=True)
				frappe.db.commit()
			except Exception as exc:
				errors.append(exc)
			finally:
				frappe.destroy()

		t1 = threading.Thread(target=_accept_worker, args=(u1,))
		t2 = threading.Thread(target=_accept_worker, args=(u2,))
		t1.start()
		t2.start()
		t1.join(timeout=15)
		t2.join(timeout=15)
		self.assertEqual(errors, [])

		# The workers saved on their own connections: start a new read here, or this one still sees
		# the database as it was before them
		frappe.db.commit()
		# Clear main thread's in-process cache so we read the Redis state written by worker threads
		frappe.local.cache.clear()
		huddle = virtual_room._get_huddle(hid)
		self.assertEqual(sorted(huddle["accepted_users"]), sorted([u1, u2]))
		self.assertEqual(len(huddle["participant_blocks"]), 3)
		for bname in huddle["participant_blocks"].values():
			self.created_blocks.append(bname)
		init_blocks = frappe.get_all(
			"Planned Work Block",
			filters={"employee": "Administrator", "work_item_label": "Huddle: Concurrent Race Huddle"},
			pluck="name",
		)
		self.assertEqual(len(init_blocks), 1)
		virtual_room.end_huddle(hid, save_timesheet=False)
		frappe.db.commit()
