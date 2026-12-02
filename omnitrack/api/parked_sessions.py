# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

import json
import uuid
from datetime import datetime, timedelta

import frappe
from frappe import _
from frappe.utils import flt, get_datetime, getdate, now_datetime, nowdate
from omnitrack.api.stopwatch import sync_active_session

PARKED_KEY_PREFIX = "omnitrack:parked_sessions:"
PARKED_TTL_SECONDS = 172800  # 48 hours


def _load_parked(user):
	raw = frappe.cache().get_value(f"{PARKED_KEY_PREFIX}{user}")
	if not raw:
		return []
	if isinstance(raw, (bytes, bytearray)):
		raw = raw.decode("utf-8")
	try:
		items = json.loads(raw) if isinstance(raw, str) else list(raw)
		return items if isinstance(items, list) else []
	except Exception:
		return []


def _save_parked(user, items):
	frappe.cache().set_value(
		f"{PARKED_KEY_PREFIX}{user}",
		json.dumps(items),
		expires_in_sec=PARKED_TTL_SECONDS,
	)


@frappe.whitelist()
def get_parked_sessions():
	user = frappe.session.user
	if user == "Guest":
		frappe.throw(_("Login required"), frappe.PermissionError)
	return _load_parked(user)


@frappe.whitelist()
def park_current_session(current_session=None):
	"""Parks the currently running session in Redis and stops the active clock
	without auto-starting a new session."""
	user = frappe.session.user
	if user == "Guest":
		frappe.throw(_("Login required"), frappe.PermissionError)

	if isinstance(current_session, str):
		try:
			current_session = json.loads(current_session)
		except Exception:
			current_session = {}
	cur = dict(current_session or {})

	now_dt = now_datetime()
	now_ms = int(now_dt.timestamp() * 1000)
	start_ms = int(cur.get("start_time_ms") or now_ms)
	elapsed_secs = max(0, int((now_ms - start_ms) / 1000))
	started_dt = datetime.fromtimestamp(start_ms / 1000.0)

	parked_item = {
		"park_id": uuid.uuid4().hex[:10],
		"title": (cur.get("notes") or "").strip() or "Paused Session",
		"project": cur.get("project") or "",
		"task_nature": cur.get("task_nature") or "Work",
		"block_name": cur.get("block_name") or "",
		"notes_list": cur.get("notes_list") or [],
		"session_date": started_dt.strftime("%Y-%m-%d"),
		"from_time": started_dt.strftime("%H:%M:%S"),
		"parked_to_time": now_dt.strftime("%H:%M:%S"),
		"elapsed_seconds": elapsed_secs,
		"parked_at": now_dt.strftime("%Y-%m-%d %H:%M:%S"),
	}

	items = _load_parked(user)
	items.insert(0, parked_item)
	_save_parked(user, items)
	sync_active_session(session_data=None, user=user)

	return {
		"parked_item": parked_item,
		"parked_sessions": items,
	}


@frappe.whitelist()
def park_and_start_session(
	current_session=None,
	new_title="Urgent Task",
	new_project=None,
	new_nature="Work",
):
	"""Parks the currently running session in Redis without closing/losing it,
	and immediately starts a fresh active session for the urgent task."""
	user = frappe.session.user
	if user == "Guest":
		frappe.throw(_("Login required"), frappe.PermissionError)

	if isinstance(current_session, str):
		try:
			current_session = json.loads(current_session)
		except Exception:
			current_session = {}
	cur = dict(current_session or {})

	now_dt = now_datetime()
	now_ms = int(now_dt.timestamp() * 1000)
	start_ms = int(cur.get("start_time_ms") or now_ms)
	elapsed_secs = max(0, int((now_ms - start_ms) / 1000))
	started_dt = datetime.fromtimestamp(start_ms / 1000.0)

	parked_item = {
		"park_id": uuid.uuid4().hex[:10],
		"title": (cur.get("notes") or "").strip() or "Paused Session",
		"project": cur.get("project") or "",
		"task_nature": cur.get("task_nature") or "Work",
		"block_name": cur.get("block_name") or "",
		"notes_list": cur.get("notes_list") or [],
		"session_date": started_dt.strftime("%Y-%m-%d"),
		"from_time": started_dt.strftime("%H:%M:%S"),
		"parked_to_time": now_dt.strftime("%H:%M:%S"),
		"elapsed_seconds": elapsed_secs,
		"parked_at": now_dt.strftime("%Y-%m-%d %H:%M:%S"),
	}

	items = _load_parked(user)
	items.insert(0, parked_item)
	_save_parked(user, items)

	new_session = {
		"is_tracking": True,
		"start_time_ms": now_ms,
		"notes": (new_title or "").strip() or "Urgent Task",
		"project": new_project or "",
		"task_nature": new_nature or "Work",
		"block_name": "",
		"notes_list": [],
	}
	sync_active_session(session_data=new_session, user=user)

	return {
		"parked_item": parked_item,
		"parked_sessions": items,
		"active_session": new_session,
	}


@frappe.whitelist()
def resume_parked_session(park_id, current_session=None):
	"""Resumes a parked session as the active session.
	If another session is currently running, parks it first so nothing is lost."""
	user = frappe.session.user
	if user == "Guest":
		frappe.throw(_("Login required"), frappe.PermissionError)

	items = _load_parked(user)
	target = next((x for x in items if x.get("park_id") == park_id), None)
	if not target:
		frappe.throw(_("Parked session not found or already closed."))

	remaining = [x for x in items if x.get("park_id") != park_id]

	if isinstance(current_session, str):
		try:
			current_session = json.loads(current_session)
		except Exception:
			current_session = {}
	cur = dict(current_session or {})
	if cur.get("is_tracking") and cur.get("start_time_ms"):
		now_dt = now_datetime()
		now_ms = int(now_dt.timestamp() * 1000)
		cur_start_ms = int(cur["start_time_ms"])
		cur_started_dt = datetime.fromtimestamp(cur_start_ms / 1000.0)
		remaining.insert(0, {
			"park_id": uuid.uuid4().hex[:10],
			"title": (cur.get("notes") or "").strip() or "Paused Session",
			"project": cur.get("project") or "",
			"task_nature": cur.get("task_nature") or "Work",
			"block_name": cur.get("block_name") or "",
			"notes_list": cur.get("notes_list") or [],
			"session_date": cur_started_dt.strftime("%Y-%m-%d"),
			"from_time": cur_started_dt.strftime("%H:%M:%S"),
			"parked_to_time": now_dt.strftime("%H:%M:%S"),
			"elapsed_seconds": max(0, int((now_ms - cur_start_ms) / 1000)),
			"parked_at": now_dt.strftime("%Y-%m-%d %H:%M:%S"),
		})

	_save_parked(user, remaining)

	now_ms = int(now_datetime().timestamp() * 1000)
	resumed_start_ms = now_ms - (int(target.get("elapsed_seconds") or 0) * 1000)
	resumed = {
		"is_tracking": True,
		"start_time_ms": resumed_start_ms,
		"notes": target.get("title") or "Resumed Session",
		"project": target.get("project") or "",
		"task_nature": target.get("task_nature") or "Work",
		"block_name": target.get("block_name") or "",
		"notes_list": target.get("notes_list") or [],
	}
	sync_active_session(session_data=resumed, user=user)

	return {
		"parked_sessions": remaining,
		"active_session": resumed,
	}


@frappe.whitelist()
def close_parked_session(park_id, session_date=None, from_time=None, to_time=None, notes=None, project=None, task_nature=None):
	"""Finalizes and logs a parked session into a Planned Work Block.
	Enforces PlannedWorkBlock.validate_no_overlapping_sessions() so overlapping intervals are blocked."""
	user = frappe.session.user
	if user == "Guest":
		frappe.throw(_("Login required"), frappe.PermissionError)

	items = _load_parked(user)
	target = next((x for x in items if x.get("park_id") == park_id), None)
	if not target:
		frappe.throw(_("Parked session not found."))

	s_date = str(getdate(session_date or target.get("session_date") or nowdate()))
	f_time = str(from_time or target.get("from_time") or "09:00:00").strip()[:8]
	t_time = str(to_time or target.get("parked_to_time") or now_datetime().strftime("%H:%M:%S")).strip()[:8]
	if len(f_time) == 5:
		f_time += ":00"
	if len(t_time) == 5:
		t_time += ":00"

	st = datetime.strptime(f"{s_date} {f_time}", "%Y-%m-%d %H:%M:%S")
	et = datetime.strptime(f"{s_date} {t_time}", "%Y-%m-%d %H:%M:%S")
	if et <= st:
		et += timedelta(days=1)
	hours = max(0.02, round((et - st).total_seconds() / 3600.0, 2))

	eff_project = project if project is not None else (target.get("project") or None)
	eff_nature = task_nature or target.get("task_nature") or "Work"

	block_name = target.get("block_name")
	if block_name and frappe.db.exists("Planned Work Block", block_name):
		block = frappe.get_doc("Planned Work Block", block_name)
	else:
		block = frappe.new_doc("Planned Work Block")
		block.employee = user
		block.work_date = s_date
		block.start_time = f_time
		block.end_time = t_time
		block.duration_hours = hours
		block.project = eff_project or None
		block.task_nature = eff_nature
		block.unplanned = 1
		block.work_item_label = (notes or target.get("title") or "Logged Session").strip()
		block.deliverable_notes = block.work_item_label

	note_lines = [str(n).strip() for n in (target.get("notes_list") or []) if str(n).strip()]
	final_note = (notes or target.get("title") or "Session").strip()
	if note_lines:
		final_note = final_note + "\n" + "\n".join(note_lines)

	block.append("sessions", {
		"session_date": s_date,
		"from_time": f_time,
		"to_time": t_time,
		"hours": hours,
		"logged_via": "Stopwatch",
		"task_nature": eff_nature,
		"notes": final_note,
	})
	block.save(ignore_permissions=True)

	remaining = [x for x in items if x.get("park_id") != park_id]
	_save_parked(user, remaining)
	return {
		"block_name": block.name,
		"hours": hours,
		"parked_sessions": remaining,
	}


@frappe.whitelist()
def discard_parked_session(park_id):
	user = frappe.session.user
	if user == "Guest":
		frappe.throw(_("Login required"), frappe.PermissionError)
	items = [x for x in _load_parked(user) if x.get("park_id") != park_id]
	_save_parked(user, items)
	return {"parked_sessions": items}
