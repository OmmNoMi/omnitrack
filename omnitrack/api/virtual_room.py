# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

import json
import uuid
from datetime import datetime, timedelta

import frappe
from frappe import _
from frappe.utils import flt, get_datetime, now_datetime, nowdate
from omnitrack.services import PairingEngine

PRESENCE_CACHE_KEY = "omnitrack:virtual_room:participants"
HUDDLE_KEY_PREFIX = "omnitrack:huddle:"
USER_HUDDLE_PREFIX = "omnitrack:huddle_user:"
INVITE_KEY_PREFIX = "omnitrack:huddle_invite:"
PRESENCE_TTL_SECONDS = 600  # 10 minutes without heartbeat expires presence
HUDDLE_TTL_SECONDS = 14400  # 4 hours max active huddle TTL
INVITE_TTL_SECONDS = 120    # 2 minutes invite window
ADMIN_ROLES = ("System Manager", "OmniTrack Admin", "OmniTrack Manager")


def _can_edit_room(user=None):
	user = user or frappe.session.user
	if user == "Administrator":
		return True
	roles = set(frappe.get_roles(user))
	return bool(roles & set(ADMIN_ROLES))


def _load_participants():
	raw = frappe.cache().get_value(PRESENCE_CACHE_KEY)
	if not raw:
		return {}
	if isinstance(raw, (bytes, bytearray)):
		raw = raw.decode("utf-8")
	try:
		data = json.loads(raw) if isinstance(raw, str) else dict(raw)
	except Exception:
		return {}

	now = now_datetime()
	active = {}
	for uid, info in (data or {}).items():
		try:
			last_seen = get_datetime(info.get("last_seen"))
			if (now - last_seen).total_seconds() <= PRESENCE_TTL_SECONDS:
				active[uid] = info
		except Exception:
			continue

	if len(active) != len(data or {}):
		_save_participants(active)
	return active


def _save_participants(participants):
	frappe.cache().set_value(
		PRESENCE_CACHE_KEY,
		json.dumps(participants),
		expires_in_sec=PRESENCE_TTL_SECONDS,
	)


def _broadcast_room_update(participants):
	try:
		frappe.publish_realtime(
			"omnitrack_virtual_room_update",
			{"participants": list(participants.values())},
		)
	except Exception:
		pass


def _user_profile(user):
	row = frappe.db.get_value(
		"User", user, ["name", "full_name", "user_image"], as_dict=True
	) or {"name": user, "full_name": user, "user_image": None}
	return {
		"user": row["name"],
		"full_name": row.get("full_name") or row["name"],
		"user_image": row.get("user_image") or "",
	}


def _get_huddle(huddle_id):
	if not huddle_id:
		return None
	raw = frappe.cache().get_value(f"{HUDDLE_KEY_PREFIX}{huddle_id}")
	if not raw:
		return None
	if isinstance(raw, (bytes, bytearray)):
		raw = raw.decode("utf-8")
	try:
		return json.loads(raw) if isinstance(raw, str) else dict(raw)
	except Exception:
		return None


def _save_huddle(huddle):
	frappe.cache().set_value(
		f"{HUDDLE_KEY_PREFIX}{huddle['huddle_id']}",
		json.dumps(huddle),
		expires_in_sec=HUDDLE_TTL_SECONDS,
	)


def _get_active_huddle_for_user(user):
	hid = frappe.cache().get_value(f"{USER_HUDDLE_PREFIX}{user}")
	if isinstance(hid, (bytes, bytearray)):
		hid = hid.decode("utf-8")
	huddle = _get_huddle(hid)
	if not huddle or huddle.get("status") != "active":
		return None
	return huddle


def _get_pending_invite_for_user(user):
	hid = frappe.cache().get_value(f"{INVITE_KEY_PREFIX}{user}")
	if isinstance(hid, (bytes, bytearray)):
		hid = hid.decode("utf-8")
	huddle = _get_huddle(hid)
	if not huddle or huddle.get("status") != "pending":
		return None
	return huddle


def get_virtual_room_payload(user=None):
	user = user or frappe.session.user
	settings = frappe.get_cached_doc("OmniTrack Settings")
	participants = _load_participants()
	return {
		"room_name": getattr(settings, "virtual_room_name", None) or "OmmNoMi Co-Work Room",
		"room_url": getattr(settings, "virtual_room_url", None) or "",
		"can_edit": _can_edit_room(user),
		"participants": list(participants.values()),
		"is_in_room": user in participants,
		"active_huddle": _get_active_huddle_for_user(user),
		"pending_invite": _get_pending_invite_for_user(user),
	}


@frappe.whitelist()
def get_virtual_room_status():
	return get_virtual_room_payload(frappe.session.user)


@frappe.whitelist()
def update_virtual_room_settings(room_name=None, room_url=None):
	if not _can_edit_room(frappe.session.user):
		frappe.throw(_("Only OmniTrack Managers or Admins can update the Virtual Room link."), frappe.PermissionError)

	clean_url = (room_url or "").strip()
	if clean_url and not (clean_url.startswith("https://") or clean_url.startswith("http://")):
		frappe.throw(_("Google Meet URL must start with https:// or http://"))

	clean_name = (room_name or "").strip() or "OmmNoMi Co-Work Room"
	frappe.db.set_single_value("OmniTrack Settings", "virtual_room_name", clean_name)
	frappe.db.set_single_value("OmniTrack Settings", "virtual_room_url", clean_url)
	frappe.clear_cache(doctype="OmniTrack Settings")
	return get_virtual_room_payload(frappe.session.user)


@frappe.whitelist()
def join_virtual_room():
	user = frappe.session.user
	if user == "Guest":
		frappe.throw(_("Login required"), frappe.PermissionError)

	participants = _load_participants()
	now_iso = now_datetime().strftime("%Y-%m-%d %H:%M:%S")
	profile = _user_profile(user)
	participants[user] = {
		**profile,
		"joined_at": participants.get(user, {}).get("joined_at") or now_iso,
		"last_seen": now_iso,
	}
	_save_participants(participants)
	_broadcast_room_update(participants)
	return get_virtual_room_payload(user)


@frappe.whitelist()
def leave_virtual_room():
	user = frappe.session.user
	participants = _load_participants()
	if user in participants:
		participants.pop(user, None)
		_save_participants(participants)
		_broadcast_room_update(participants)
	return get_virtual_room_payload(user)


@frappe.whitelist()
def heartbeat_virtual_room():
	user = frappe.session.user
	participants = _load_participants()
	if user in participants:
		participants[user]["last_seen"] = now_datetime().strftime("%Y-%m-%d %H:%M:%S")
		_save_participants(participants)
	return {"ok": True, "count": len(participants)}


@frappe.whitelist()
def send_huddle_invite(target_user=None, target_users=None, duration_mins=15, topic="", project=None, task=None, meet_url=None):
	initiator = frappe.session.user
	if target_users is not None:
		if isinstance(target_users, str):
			try:
				parsed = json.loads(target_users)
				targets = parsed if isinstance(parsed, list) else [x.strip() for x in target_users.split(",") if x.strip()]
			except Exception:
				targets = [x.strip() for x in target_users.split(",") if x.strip()]
		else:
			targets = list(target_users)
	elif target_user:
		targets = [target_user]
	else:
		targets = []

	targets = [u for u in dict.fromkeys(targets) if u and u != initiator]
	if not targets:
		frappe.throw(_("Select at least one teammate to invite."))
	for u in targets:
		if not frappe.db.exists("User", u):
			frappe.throw(_("Selected teammate {0} does not exist.").format(u))

	mins = max(5, min(120, int(duration_mins or 15)))
	huddle_id = uuid.uuid4().hex[:12]
	init_profile = _user_profile(initiator)
	target_profiles = [_user_profile(u) for u in targets]

	settings_url = frappe.db.get_single_value("OmniTrack Settings", "virtual_room_url") or ""
	resolved_meet_url = (meet_url or "").strip() or settings_url
	if resolved_meet_url and not (resolved_meet_url.startswith("https://") or resolved_meet_url.startswith("http://")):
		frappe.throw(_("Meet URL must start with https:// or http://"))

	huddle = {
		"huddle_id": huddle_id,
		"initiator": initiator,
		"initiator_name": init_profile["full_name"],
		"target_user": targets[0],
		"target_name": target_profiles[0]["full_name"],
		"target_users": targets,
		"target_names": [p["full_name"] for p in target_profiles],
		"accepted_users": [],
		"participant_blocks": {},
		"duration_mins": mins,
		"topic": (topic or "").strip() or "Quick Huddle",
		"project": (project or "").strip() or None,
		"task": (task or "").strip() or None,
		"meet_url": resolved_meet_url,
		"status": "pending",
		"created_at": now_datetime().strftime("%Y-%m-%d %H:%M:%S"),
	}
	_save_huddle(huddle)
	for u in targets:
		frappe.cache().set_value(
			f"{INVITE_KEY_PREFIX}{u}", huddle_id, expires_in_sec=INVITE_TTL_SECONDS
		)
		try:
			frappe.publish_realtime("omnitrack_huddle_invite", huddle, user=u)
		except Exception:
			pass
	return huddle


def _create_huddle_block(owner, partner, duration_mins, topic, start_dt, end_dt, project=None, task=None):
	block = frappe.new_doc("Planned Work Block")
	block.employee = owner
	block.work_date = nowdate()
	block.start_time = start_dt.strftime("%H:%M:%S")
	block.end_time = end_dt.strftime("%H:%M:%S")
	block.duration_hours = round(int(duration_mins) / 60.0, 2)
	block.task_nature = "Meeting"
	block.unplanned = 1
	block.status = "In Progress"
	if project and frappe.db.exists("Project", project):
		block.project = project
	if task and frappe.db.exists("Task", task):
		block.task = task
	if partner and partner != owner:
		block.pairing_partner = partner
	block.work_item_label = f"Huddle: {topic}"
	block.deliverable_notes = f"Timed Huddle ({duration_mins}m): {topic}"
	block.insert(ignore_permissions=True)
	return block


@frappe.whitelist()
def respond_huddle_invite(huddle_id, accept=True):
	user = frappe.session.user
	huddle = _get_huddle(huddle_id)
	if not huddle:
		frappe.throw(_("Huddle invite expired or not found."))

	allowed = set(huddle.get("target_users") or [huddle.get("target_user")]) | {huddle["initiator"]}
	if user not in allowed:
		frappe.throw(_("Not authorized for this huddle."), frappe.PermissionError)

	frappe.cache().delete_value(f"{INVITE_KEY_PREFIX}{user}")
	accepted = str(accept).lower() in ("1", "true", "yes") if not isinstance(accept, bool) else accept

	if not accepted:
		targets = huddle.get("target_users") or [huddle.get("target_user")]
		if len(targets) <= 1 and huddle.get("status") == "pending":
			huddle["status"] = "declined"
			_save_huddle(huddle)
			try:
				frappe.publish_realtime("omnitrack_huddle_declined", huddle, user=huddle["initiator"])
			except Exception:
				pass
		return huddle

	now_dt = now_datetime()
	end_dt = now_dt + timedelta(minutes=int(huddle["duration_mins"]))
	blocks = dict(huddle.get("participant_blocks") or {})
	accepted_users = list(dict.fromkeys(huddle.get("accepted_users") or []))

	if huddle.get("status") != "active":
		init_block = _create_huddle_block(
			huddle["initiator"], user, huddle["duration_mins"], huddle["topic"], now_dt, end_dt,
			project=huddle.get("project"), task=huddle.get("task"),
		)
		blocks[huddle["initiator"]] = init_block.name
		huddle.update({
			"status": "active",
			"started_at": now_dt.strftime("%Y-%m-%d %H:%M:%S"),
			"ends_at": end_dt.strftime("%Y-%m-%d %H:%M:%S"),
			"block_name": init_block.name,
		})

	if user != huddle["initiator"] and user not in blocks:
		u_block = _create_huddle_block(
			user, huddle["initiator"], huddle["duration_mins"], huddle["topic"], now_dt, end_dt,
			project=huddle.get("project"), task=huddle.get("task"),
		)
		blocks[user] = u_block.name
		# Link primary pair if 1-on-1
		init_bname = blocks.get(huddle["initiator"])
		if init_bname and not frappe.db.get_value("Planned Work Block", init_bname, "paired_block"):
			frappe.db.set_value("Planned Work Block", init_bname, "paired_block", u_block.name, update_modified=False)
			frappe.db.set_value("Planned Work Block", u_block.name, "paired_block", init_bname, update_modified=False)

	if user not in accepted_users:
		accepted_users.append(user)

	huddle["participant_blocks"] = blocks
	huddle["accepted_users"] = accepted_users
	_save_huddle(huddle)

	for participant in {huddle["initiator"], *accepted_users}:
		frappe.cache().set_value(
			f"{USER_HUDDLE_PREFIX}{participant}", huddle_id, expires_in_sec=HUDDLE_TTL_SECONDS
		)
		try:
			frappe.publish_realtime("omnitrack_huddle_started", huddle, user=participant)
		except Exception:
			pass

	return huddle


@frappe.whitelist()
def extend_huddle(huddle_id, extra_mins=10):
	user = frappe.session.user
	huddle = _get_huddle(huddle_id)
	if not huddle or huddle.get("status") != "active":
		frappe.throw(_("Active huddle not found."))
	allowed = {huddle["initiator"], *(huddle.get("accepted_users") or []), *(huddle.get("target_users") or [huddle.get("target_user")])}
	if user not in allowed:
		frappe.throw(_("Not authorized."), frappe.PermissionError)

	mins = max(5, min(60, int(extra_mins or 10)))
	base_end = max(get_datetime(huddle["ends_at"]), now_datetime())
	new_end = base_end + timedelta(minutes=mins)
	huddle["ends_at"] = new_end.strftime("%Y-%m-%d %H:%M:%S")
	huddle["duration_mins"] = int(huddle["duration_mins"]) + mins
	_save_huddle(huddle)

	for participant in ({huddle["initiator"], *(huddle.get("accepted_users") or [])}):
		try:
			frappe.publish_realtime("omnitrack_huddle_updated", huddle, user=participant)
		except Exception:
			pass
	return huddle


@frappe.whitelist()
def end_huddle(huddle_id, save_timesheet=True):
	user = frappe.session.user
	huddle = _get_huddle(huddle_id)
	if not huddle:
		return {"ok": True, "already_closed": True}
	allowed = {huddle["initiator"], *(huddle.get("accepted_users") or []), *(huddle.get("target_users") or [huddle.get("target_user")])}
	if user not in allowed:
		frappe.throw(_("Not authorized."), frappe.PermissionError)

	now_dt = now_datetime()
	started_dt = get_datetime(huddle.get("started_at") or now_dt)
	if (now_dt - started_dt).total_seconds() < 60:
		started_dt = now_dt - timedelta(minutes=1)
	elapsed_secs = max(60, int((now_dt - started_dt).total_seconds()))
	actual_hours = round(elapsed_secs / 3600.0, 2)
	if actual_hours <= 0:
		actual_hours = 0.02

	should_save = str(save_timesheet).lower() in ("1", "true", "yes") if not isinstance(save_timesheet, bool) else save_timesheet

	block_names = list(dict.fromkeys((huddle.get("participant_blocks") or {}).values()))
	if not block_names and huddle.get("block_name"):
		block_names = [huddle["block_name"]]

	if should_save:
		for bname in block_names:
			if not bname or not frappe.db.exists("Planned Work Block", bname):
				continue
			block = frappe.get_doc("Planned Work Block", bname)
			block.start_time = started_dt.strftime("%H:%M:%S")
			block.end_time = now_dt.strftime("%H:%M:%S")
			block.duration_hours = actual_hours
			block.status = "Completed"
			block.append("sessions", {
				"session_date": str(block.work_date),
				"from_time": started_dt.strftime("%H:%M:%S"),
				"to_time": now_dt.strftime("%H:%M:%S"),
				"hours": actual_hours,
				"logged_via": "Stopwatch",
				"task_nature": "Meeting",
				"notes": f"Huddle ({huddle.get('topic', 'Team Huddle')})",
			})
			block.save(ignore_permissions=True)

	huddle["status"] = "ended"
	huddle["ended_at"] = now_dt.strftime("%Y-%m-%d %H:%M:%S")
	huddle["actual_hours"] = actual_hours
	_save_huddle(huddle)

	for participant in ({huddle["initiator"], *(huddle.get("accepted_users") or []), *(huddle.get("target_users") or [])}):
		frappe.cache().delete_value(f"{USER_HUDDLE_PREFIX}{participant}")
		try:
			frappe.publish_realtime("omnitrack_huddle_ended", huddle, user=participant)
		except Exception:
			pass

	return huddle
