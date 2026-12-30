# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

import json
import re
import uuid
from datetime import datetime, timedelta
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.utils import flt, get_datetime, get_system_timezone, now_datetime, nowdate
from omnitrack.api.timesheet import append_session_rows, refresh_after_logging
from omnitrack.permissions import can_access_user_data, check_timesheet_date_permission, is_project_client

PRESENCE_HASH_KEY = "omnitrack:virtual_room:participants_hash"
HUDDLE_KEY_PREFIX = "omnitrack:huddle:"
USER_HUDDLE_PREFIX = "omnitrack:huddle_user:"
INVITE_KEY_PREFIX = "omnitrack:huddle_invite:"
SENT_KEY_PREFIX = "omnitrack:huddle_sent:"
HUDDLE_LOCK_PREFIX = "omnitrack:huddle_lock:"
PRESENCE_TTL_SECONDS = 180  # three missed heartbeats: the browser is gone
TAB_CLOSED_TTL_SECONDS = 30  # time for a reload; opening the page later is not joining again
HUDDLE_TTL_SECONDS = 14400  # 4 hours max active huddle TTL
INVITE_TTL_SECONDS = 120    # 2 minutes invite window
ADMIN_ROLES = ("System Manager", "OmniTrack Admin", "OmniTrack Manager")
DEFAULT_ROOM_NAME = "Co-Work Room"
MEET_HOST = "meet.google.com"
HOST_NAME = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)+")


def _can_edit_room(user=None):
	user = user or frappe.session.user
	if user == "Administrator":
		return True
	roles = set(frappe.get_roles(user))
	return bool(roles & set(ADMIN_ROLES))


def _decode(val):
	if isinstance(val, (bytes, bytearray)):
		return val.decode("utf-8")
	return val


def _load_presence():
	"""Everyone seen lately, with those whose tab has just closed still marked as such."""
	cache = frappe.cache()
	raw_map = cache.hgetall(PRESENCE_HASH_KEY) or {}
	now = now_datetime()
	active = {}
	for k, v in raw_map.items():
		uid = _decode(k)
		raw_val = _decode(v)
		try:
			info = json.loads(raw_val) if isinstance(raw_val, str) else dict(raw_val)
			last_seen = get_datetime(info.get("last_seen"))
			ttl = TAB_CLOSED_TTL_SECONDS if info.get("tab_closed") else PRESENCE_TTL_SECONDS
			if (now - last_seen).total_seconds() <= ttl:
				active[uid] = info
			else:
				cache.hdel(PRESENCE_HASH_KEY, uid)
		except Exception:
			cache.hdel(PRESENCE_HASH_KEY, uid)
	return active


def _load_participants():
	return {uid: info for uid, info in _load_presence().items() if not info.get("tab_closed")}


def _broadcast_room_update():
	"""Tells open pages to ask again. It reaches every desk user, clients too, so it carries no names."""
	try:
		frappe.publish_realtime("omnitrack_virtual_room_update", {})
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


def _huddle_lock(huddle_id):
	site = getattr(frappe.local, "site", None) or "default"
	return frappe.cache().lock(f"{site}:{HUDDLE_LOCK_PREFIX}{huddle_id}", timeout=30)


def _get_huddle(huddle_id):
	if not huddle_id:
		return None
	raw = _decode(frappe.cache().get_value(f"{HUDDLE_KEY_PREFIX}{huddle_id}"))
	if not raw:
		return None
	try:
		return json.loads(raw) if isinstance(raw, str) else dict(raw)
	except Exception:
		return None


def link_hosts(text=None):
	"""Meeting sites an admin has allowed besides Google Meet, one per line."""
	if text is None:
		text = frappe.db.get_single_value("OmniTrack Settings", "virtual_room_link_hosts")
	return [h.lower() for h in re.split(r"[\s,]+", text or "") if h]


def _is_meeting_link(url, hosts):
	try:
		parsed = urlparse(url)
		host, port = parsed.hostname or "", parsed.port
	except ValueError:
		return False
	# The host must be the whole of what stands before the path. A name before an @, or a backslash,
	# makes a browser open another site than the one that seems to be written there.
	if parsed.scheme != "https" or port not in (None, 443) or "@" in parsed.netloc or not HOST_NAME.fullmatch(host):
		return False
	return host == MEET_HOST or any(host == h or host.endswith(f".{h}") for h in hosts)


def clean_link(url, hosts=None):
	"""A link people will be sent to: on Google Meet or a site an admin allowed, or nothing."""
	clean = (url or "").strip()
	if not clean:
		return ""
	hosts = link_hosts() if hosts is None else hosts
	if not _is_meeting_link(clean, hosts):
		frappe.throw(_("The link must start with https:// and be on one of these sites: {0}").format(", ".join([MEET_HOST, *hosts])))
	return clean


def _room_link():
	"""The room's saved link. One saved before the rule, or on a site no longer allowed, is not offered."""
	url = (frappe.db.get_single_value("OmniTrack Settings", "virtual_room_url") or "").strip()
	return url if url and _is_meeting_link(url, link_hosts()) else ""


def _site_epoch_ms(site_dt):
	"""A site-time moment as epoch milliseconds, so a browser in any timezone counts to the same end."""
	return int(get_datetime(site_dt).replace(tzinfo=ZoneInfo(get_system_timezone())).timestamp() * 1000)


def _save_huddle(huddle):
	if huddle.get("ends_at"):
		huddle["ends_at_ms"] = _site_epoch_ms(huddle["ends_at"])
	frappe.cache().set_value(
		f"{HUDDLE_KEY_PREFIX}{huddle['huddle_id']}",
		json.dumps(huddle),
		expires_in_sec=HUDDLE_TTL_SECONDS,
	)


def _get_active_huddle_for_user(user):
	hid = _decode(frappe.cache().get_value(f"{USER_HUDDLE_PREFIX}{user}"))
	huddle = _get_huddle(hid)
	if not huddle or huddle.get("status") != "active":
		return None
	return huddle


def _get_pending_invite_for_user(user):
	hid = _decode(frappe.cache().get_value(f"{INVITE_KEY_PREFIX}{user}"))
	huddle = _get_huddle(hid)
	if not huddle or huddle.get("status") not in ("pending", "active"):
		return None
	return huddle


def _get_sent_invite_for_user(user):
	"""The invite this person sent, until someone accepts it, everyone declines or it runs out."""
	huddle = _get_huddle(_decode(frappe.cache().get_value(f"{SENT_KEY_PREFIX}{user}")))
	if not huddle or huddle.get("status") not in ("pending", "declined"):
		return None
	return huddle


def get_virtual_room_payload(user=None):
	user = user or frappe.session.user
	if user == "Guest" or is_project_client(user):
		return None
	settings = frappe.get_cached_doc("OmniTrack Settings")
	presence = _load_presence()
	participants = {uid: info for uid, info in presence.items() if not info.get("tab_closed")}
	return {
		"room_name": getattr(settings, "virtual_room_name", None) or DEFAULT_ROOM_NAME,
		"room_url": _room_link(),
		"can_edit": _can_edit_room(user),
		"participants": list(participants.values()),
		# Still true just after a reload: the page then sends a heartbeat, which brings them back
		"is_in_room": user in presence,
		"active_huddle": _get_active_huddle_for_user(user),
		"pending_invite": _get_pending_invite_for_user(user),
		"sent_invite": _get_sent_invite_for_user(user),
	}


@frappe.whitelist()
def get_virtual_room_status():
	user = frappe.session.user
	if user == "Guest" or is_project_client(user):
		frappe.throw(_("Not authorized to view the team room."), frappe.PermissionError)
	return get_virtual_room_payload(user)


@frappe.whitelist(methods=["POST"])
def update_virtual_room_settings(room_name=None, room_url=None):
	if not _can_edit_room(frappe.session.user):
		frappe.throw(_("Only OmniTrack Managers or Admins can update the room link."), frappe.PermissionError)

	clean_url = clean_link(room_url)

	clean_name = (room_name or "").strip() or DEFAULT_ROOM_NAME
	frappe.db.set_single_value("OmniTrack Settings", "virtual_room_name", clean_name)
	frappe.db.set_single_value("OmniTrack Settings", "virtual_room_url", clean_url)
	frappe.clear_cache(doctype="OmniTrack Settings")
	return get_virtual_room_payload(frappe.session.user)


@frappe.whitelist(methods=["POST"])
def join_virtual_room():
	user = frappe.session.user
	if user == "Guest" or is_project_client(user):
		frappe.throw(_("Not authorized to join the team room."), frappe.PermissionError)

	now_iso = now_datetime().strftime("%Y-%m-%d %H:%M:%S")
	existing_raw = _decode(frappe.cache().hget(PRESENCE_HASH_KEY, user))
	joined_at = now_iso
	if existing_raw:
		try:
			joined_at = json.loads(existing_raw).get("joined_at") or now_iso
		except Exception:
			pass

	profile = _user_profile(user)
	entry = {**profile, "joined_at": joined_at, "last_seen": now_iso}
	frappe.cache().hset(PRESENCE_HASH_KEY, user, json.dumps(entry))
	_broadcast_room_update()
	return get_virtual_room_payload(user)


@frappe.whitelist(methods=["POST"])
def leave_virtual_room(tab_closed=0):
	"""Leave the room. A closing tab only steps out: a reload looks the same to the browser, and the
	person may have another tab open. The next heartbeat brings them back, or the entry runs out."""
	user = frappe.session.user
	if user == "Guest" or is_project_client(user):
		frappe.throw(_("Not authorized."), frappe.PermissionError)
	if frappe.utils.cint(tab_closed):
		entry = _load_presence().get(user)
		if entry:
			now_iso = now_datetime().strftime("%Y-%m-%d %H:%M:%S")
			frappe.cache().hset(PRESENCE_HASH_KEY, user, json.dumps({**entry, "last_seen": now_iso, "tab_closed": 1}))
	else:
		frappe.cache().hdel(PRESENCE_HASH_KEY, user)
	_broadcast_room_update()
	return get_virtual_room_payload(user)


@frappe.whitelist(methods=["POST"])
def heartbeat_virtual_room():
	user = frappe.session.user
	if user == "Guest" or is_project_client(user):
		return {"ok": False, "count": 0}
	now_iso = now_datetime().strftime("%Y-%m-%d %H:%M:%S")
	existing_raw = _decode(frappe.cache().hget(PRESENCE_HASH_KEY, user))
	joined_at = now_iso
	was_shown = False
	if existing_raw:
		try:
			existing = json.loads(existing_raw)
			joined_at = existing.get("joined_at") or now_iso
			was_shown = not existing.get("tab_closed")
		except Exception:
			pass
	profile = _user_profile(user)
	entry = {**profile, "joined_at": joined_at, "last_seen": now_iso}
	# Re-add caller if missing (e.g. after TTL expiry or concurrent write)
	frappe.cache().hset(PRESENCE_HASH_KEY, user, json.dumps(entry))
	participants = _load_participants()
	if not was_shown:
		_broadcast_room_update()
	return {"ok": True, "count": len(participants)}


@frappe.whitelist(methods=["POST"])
def send_huddle_invite(target_user=None, target_users=None, duration_mins=15, topic="", project=None, task=None, meet_url=None):
	initiator = frappe.session.user
	if initiator == "Guest" or is_project_client(initiator):
		frappe.throw(_("Not authorized to start a team huddle."), frappe.PermissionError)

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
		found = frappe.db.get_value("User", u, ["enabled", "user_type"], as_dict=True)
		if not found:
			frappe.throw(_("Selected teammate {0} does not exist.").format(u))
		if not found.enabled or found.user_type != "System User" or is_project_client(u):
			frappe.throw(_("{0} is not an active teammate, so they cannot be invited.").format(u))
		if not can_access_user_data(u, initiator):
			frappe.throw(_("Not authorized to invite {0}.").format(u), frappe.PermissionError)

	clean_project = (project or "").strip() or None
	clean_task = (task or "").strip() or None
	if clean_project:
		if not frappe.db.exists("Project", clean_project):
			frappe.throw(_("Selected project does not exist."))
		if not frappe.has_permission("Project", "read", clean_project, user=initiator):
			frappe.throw(_("Not permitted to log time on project {0}.").format(clean_project), frappe.PermissionError)
	if clean_task:
		if not frappe.db.exists("Task", clean_task):
			frappe.throw(_("Selected task does not exist."))
		if not frappe.has_permission("Task", "read", clean_task, user=initiator):
			frappe.throw(_("Not permitted to log time on task {0}.").format(clean_task), frappe.PermissionError)

	mins = max(5, min(120, int(duration_mins or 15)))
	huddle_id = uuid.uuid4().hex[:12]
	init_profile = _user_profile(initiator)
	target_profiles = [_user_profile(u) for u in targets]

	resolved_meet_url = clean_link(meet_url) or _room_link()

	huddle = {
		"huddle_id": huddle_id,
		"initiator": initiator,
		"initiator_name": init_profile["full_name"],
		"target_user": targets[0],
		"target_name": target_profiles[0]["full_name"],
		"target_users": targets,
		"target_names": [p["full_name"] for p in target_profiles],
		"accepted_users": [],
		"declined_users": [],
		"declined_names": [],
		"participant_blocks": {},
		"duration_mins": mins,
		"topic": (topic or "").strip() or "Quick Huddle",
		"project": clean_project,
		"task": clean_task,
		"meet_url": resolved_meet_url,
		"status": "pending",
		"created_at": now_datetime().strftime("%Y-%m-%d %H:%M:%S"),
	}
	_save_huddle(huddle)
	frappe.cache().set_value(f"{SENT_KEY_PREFIX}{initiator}", huddle_id, expires_in_sec=INVITE_TTL_SECONDS)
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
	block.task_nature = "Work"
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


@frappe.whitelist(methods=["POST"])
def respond_huddle_invite(huddle_id, accept=True):
	user = frappe.session.user
	with _huddle_lock(huddle_id):
		huddle = _get_huddle(huddle_id)
		if not huddle:
			frappe.throw(_("This invite has expired."))

		allowed = set(huddle.get("target_users") or [huddle.get("target_user")])
		if user not in allowed:
			frappe.throw(_("Not authorized for this huddle."), frappe.PermissionError)

		invite_key = f"{INVITE_KEY_PREFIX}{user}"
		active_invite = _decode(frappe.cache().get_value(invite_key))
		if active_invite != huddle_id:
			frappe.throw(_("This invite has expired."))
		frappe.cache().delete_value(invite_key)

		accepted = str(accept).lower() in ("1", "true", "yes") if not isinstance(accept, bool) else accept

		if huddle.get("status") not in ("pending", "active"):
			frappe.throw(_("This huddle has already ended or been declined."))

		if not accepted:
			targets = huddle.get("target_users") or [huddle.get("target_user")]
			if huddle.get("status") == "pending":
				huddle["declined_users"] = [*(huddle.get("declined_users") or []), user]
				huddle["declined_names"] = [*(huddle.get("declined_names") or []), _user_profile(user)["full_name"]]
				if set(targets) <= set(huddle["declined_users"]):
					huddle["status"] = "declined"
				_save_huddle(huddle)
				try:
					frappe.publish_realtime("omnitrack_huddle_declined", huddle, user=huddle["initiator"])
				except Exception:
					pass
			return huddle

		now_dt = now_datetime()
		if huddle.get("status") == "active":
			# Someone who comes in late shares the end everyone else sees
			end_dt = max(get_datetime(huddle["ends_at"]), now_dt + timedelta(minutes=1))
		else:
			end_dt = now_dt + timedelta(minutes=int(huddle["duration_mins"]))
		blocks = dict(huddle.get("participant_blocks") or {})
		accepted_users = list(dict.fromkeys(huddle.get("accepted_users") or []))

		if huddle.get("status") == "pending":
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

		if user not in blocks:
			u_block = _create_huddle_block(
				user, huddle["initiator"], huddle["duration_mins"], huddle["topic"], now_dt, end_dt,
				project=huddle.get("project"), task=huddle.get("task"),
			)
			blocks[user] = u_block.name
			init_bname = blocks.get(huddle["initiator"])
			if init_bname and not frappe.db.get_value("Planned Work Block", init_bname, "paired_block"):
				frappe.db.set_value("Planned Work Block", init_bname, "paired_block", u_block.name, update_modified=False)
				frappe.db.set_value("Planned Work Block", u_block.name, "paired_block", init_bname, update_modified=False)

		if user not in accepted_users:
			accepted_users.append(user)

		# Each person's time counts from when they came in
		huddle["joined_at"] = {huddle["initiator"]: huddle["started_at"], **(huddle.get("joined_at") or {})}
		huddle["joined_at"].setdefault(user, now_dt.strftime("%Y-%m-%d %H:%M:%S"))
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


def _logged_span(from_dt, to_dt):
	"""At least a minute, and never reaching back past midnight to get it."""
	if (to_dt - from_dt).total_seconds() < 60:
		from_dt = max(to_dt - timedelta(minutes=1), to_dt.replace(hour=0, minute=0, second=0, microsecond=0))
		if to_dt <= from_dt:
			to_dt = from_dt + timedelta(minutes=1)
	return from_dt, to_dt, round((to_dt - from_dt).total_seconds() / 3600.0, 2) or 0.02


def _huddle_blocks(huddle):
	"""Every participant's Planned Work Block that still exists."""
	names = list(dict.fromkeys((huddle.get("participant_blocks") or {}).values()))
	if not names and huddle.get("block_name"):
		names = [huddle["block_name"]]
	return [frappe.get_doc("Planned Work Block", n) for n in names if n and frappe.db.exists("Planned Work Block", n)]


@frappe.whitelist(methods=["POST"])
def extend_huddle(huddle_id, extra_mins=10):
	user = frappe.session.user
	with _huddle_lock(huddle_id):
		huddle = _get_huddle(huddle_id)
		if not huddle or huddle.get("status") != "active":
			frappe.throw(_("Active huddle not found."))
		allowed = {huddle["initiator"], *(huddle.get("accepted_users") or [])}
		if user not in allowed:
			frappe.throw(_("Not authorized."), frappe.PermissionError)

		mins = max(5, min(60, int(extra_mins or 10)))
		base_end = max(get_datetime(huddle["ends_at"]), now_datetime())
		new_end = base_end + timedelta(minutes=mins)
		huddle["ends_at"] = new_end.strftime("%Y-%m-%d %H:%M:%S")
		huddle["duration_mins"] = int(huddle["duration_mins"]) + mins
		# The blocks move too: the cleanup reads their end time and would cancel a huddle still running
		for block in _huddle_blocks(huddle):
			block.end_time = new_end.strftime("%H:%M:%S")
			block.save(ignore_permissions=True)
		_save_huddle(huddle)

		for participant in allowed:
			try:
				frappe.publish_realtime("omnitrack_huddle_updated", huddle, user=participant)
			except Exception:
				pass
		return huddle


@frappe.whitelist(methods=["POST"])
def end_huddle(huddle_id, save_timesheet=True):
	user = frappe.session.user
	with _huddle_lock(huddle_id):
		huddle = _get_huddle(huddle_id)
		if not huddle:
			return {"ok": True, "already_closed": True}
		allowed = {huddle["initiator"], *(huddle.get("accepted_users") or [])}
		if user not in allowed:
			frappe.throw(_("Not authorized."), frappe.PermissionError)

		if huddle.get("status") != "active":
			return {"ok": True, "already_closed": True}

		now_dt = now_datetime()
		started_dt, _end, actual_hours = _logged_span(get_datetime(huddle.get("started_at") or now_dt), now_dt)

		should_save = str(save_timesheet).lower() in ("1", "true", "yes") if not isinstance(save_timesheet, bool) else save_timesheet
		if should_save:
			check_timesheet_date_permission(started_dt.strftime("%Y-%m-%d"), user=user)

		logged_blocks = []
		session_marker = f"[huddle:{huddle_id}]"
		person_of = {name: person for person, name in (huddle.get("participant_blocks") or {}).items()}
		joined_at = huddle.get("joined_at") or {}
		for block in _huddle_blocks(huddle):
			if not should_save:
				block.status = "Cancelled"
				block.save(ignore_permissions=True)
				continue

			if any(session_marker in (getattr(r, "notes", "") or "") for r in (block.sessions or [])):
				continue

			own_start, own_end, own_hours = _logged_span(
				get_datetime(joined_at.get(person_of.get(block.name)) or started_dt), now_dt
			)
			block.start_time = own_start.strftime("%H:%M:%S")
			block.end_time = own_end.strftime("%H:%M:%S")
			block.duration_hours = own_hours
			block.status = "Completed"
			append_session_rows(
				block,
				own_start.strftime("%Y-%m-%d"),
				own_start.strftime("%H:%M:%S"),
				own_end.strftime("%H:%M:%S"),
				hours=own_hours,
				notes=f"Huddle ({huddle.get('topic', 'Team Huddle')}) {session_marker}",
				logged_via="Stopwatch",
				task_nature="Work",
			)
			block.save(ignore_permissions=True)
			logged_blocks.append(block)

		# Ended only once every block is saved. A failed save rolls the database back but not Redis,
		# so marking it first would turn the retry into "already closed" and lose everyone's time.
		# The marker in the notes is what stops a retry from logging the same huddle twice.
		huddle["status"] = "ended"
		huddle["ended_at"] = now_dt.strftime("%Y-%m-%d %H:%M:%S")
		huddle["actual_hours"] = actual_hours
		_save_huddle(huddle)

		for block in logged_blocks:
			refresh_after_logging(block)

		for participant in ({huddle["initiator"], *(huddle.get("accepted_users") or []), *(huddle.get("target_users") or [])}):
			frappe.cache().delete_value(f"{USER_HUDDLE_PREFIX}{participant}")
			try:
				frappe.publish_realtime("omnitrack_huddle_ended", huddle, user=participant)
			except Exception:
				pass

		return huddle


def close_expired_huddle_blocks(now_dt=None):
	"""Scheduled cleanup: cancels any In Progress huddle blocks whose end time passed
	at least 30 minutes ago and that have no logged sessions."""
	now_dt = now_dt or now_datetime()
	open_blocks = frappe.get_all(
		"Planned Work Block",
		filters={
			"status": ["in", ["In Progress", "Planned"]],
			"work_item_label": ["like", "Huddle:%"],
			# What _create_huddle_block writes: a block someone planned and named "Huddle: ..." is theirs
			"unplanned": 1,
			"deliverable_notes": ["like", "Timed Huddle (%"],
		},
		fields=["name", "work_date", "start_time", "end_time", "actual_hours"],
		limit=200,
	)
	for row in open_blocks:
		if flt(row.get("actual_hours")) > 0:
			continue
		try:
			end_dt = get_datetime(f"{row['work_date']} {row['end_time'] or '23:59:59'}")
			if row.get("start_time") and row.get("end_time"):
				start_dt = get_datetime(f"{row['work_date']} {row['start_time']}")
				if end_dt < start_dt:
					end_dt = end_dt + timedelta(days=1)
			if (now_dt - end_dt).total_seconds() >= 1800:
				doc = frappe.get_doc("Planned Work Block", row["name"])
				if not doc.sessions:
					doc.status = "Cancelled"
					doc.flags.ignore_past_block_lock = True
					doc.save(ignore_permissions=True)
		except Exception:
			continue
