# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

import json
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.utils import get_system_timezone, getdate, now_datetime, nowdate
from omnitrack.api.stopwatch import get_active_session, sync_active_session
from omnitrack.api.timesheet import log_work_session
from omnitrack.permissions import (
	can_change_others_time,
	check_timesheet_date_permission,
	is_project_client,
)
from omnitrack.utils.block_tasks import attach_session_tasks, clean_session_tasks, set_row_done
from omnitrack.utils.session_lines import compose_wrap_note

PARKED_DEFAULT_KEY = "omnitrack_parked_sessions"
PARKED_LOCK_PREFIX = "omnitrack:parked_lock:"
# A forgotten stopwatch is asked about after a day, and can still be parked for a month
DAY_MS = 24 * 60 * 60 * 1000
MAX_RUNNING_MS = 31 * DAY_MS
# A default is a TEXT column, 65,535 bytes: past that nothing more can be kept
MAX_PARKED_BYTES = 60_000


def _parked_lock(user):
	site = getattr(frappe.local, "site", None) or "default"
	return frappe.cache().lock(f"{site}:{PARKED_LOCK_PREFIX}{user}", timeout=30)


def _require_team_user():
	user = frappe.session.user
	if user == "Guest" or is_project_client(user):
		frappe.throw(_("Not authorized to manage team work sessions."), frappe.PermissionError)
	return user


def _parse_session_payload(current_session):
	if isinstance(current_session, str):
		try:
			current_session = json.loads(current_session)
		except ValueError:
			current_session = {}
	return dict(current_session) if isinstance(current_session, dict) else {}


def _site_tz():
	try:
		return ZoneInfo(get_system_timezone() or "Asia/Kolkata")
	except Exception:
		return ZoneInfo("UTC")


def _now_ms(now_dt):
	return int(now_dt.replace(tzinfo=_site_tz()).timestamp() * 1000)


def _build_parked_item(cur, now_dt):
	tz = _site_tz()
	now_ms = _now_ms(now_dt)
	try:
		start_ms = int(cur.get("start_time_ms") or 0)
	except (TypeError, ValueError, OverflowError):
		start_ms = 0
	# The browser sends this. A time no session can have started at would be parked as years of work
	if not now_ms - MAX_RUNNING_MS <= start_ms <= now_ms + DAY_MS:
		frappe.throw(_("There is no running session to park."))
	start_ms = min(start_ms, now_ms)  # a browser clock that runs ahead
	elapsed_secs = max(0, int((now_ms - start_ms) / 1000))
	started_dt = datetime.fromtimestamp(start_ms / 1000.0, tz=tz).replace(tzinfo=None)
	return {
		"park_id": uuid.uuid4().hex[:10],
		"title": (cur.get("notes") or "").strip() or "Paused Session",
		"project": cur.get("project") or "",
		"task_nature": cur.get("task_nature") or "Work",
		"block_name": cur.get("block_name") or "",
		"notes_list": cur.get("notes_list") or [],
		"session_tasks": clean_session_tasks(cur.get("session_tasks")),
		"session_date": started_dt.strftime("%Y-%m-%d"),
		"from_time": started_dt.strftime("%H:%M:%S"),
		"parked_to_time": now_dt.strftime("%H:%M:%S"),
		"elapsed_seconds": elapsed_secs,
		"parked_at": now_dt.strftime("%Y-%m-%d %H:%M:%S"),
	}


def _put_parked_tasks_on(block, session_tasks):
	"""Puts the parked time's tasks on its block. A task the block already has is only ticked, never
	added a second time."""
	on_block = {row.work_item: row for row in block.get("tasks") or []}
	new_tasks = []
	for task in clean_session_tasks(session_tasks):
		# A Task may be named "task:<name>" here, and is kept on the block as its bare name
		row = on_block.get(task["ref"].removeprefix("task:"))
		if not row:
			new_tasks.append(task)
		elif task["status"] == "Completed" and row.status != "Completed":
			set_row_done(row, True)
	attach_session_tasks(block, new_tasks)


def _existing_project(project):
	"""The project's name, or None. As for time logged any other way, it only has to exist:
	an employee may log time on a project whose record they cannot open."""
	clean = (project or "").strip() or None
	if not clean:
		return None
	if not frappe.db.exists("Project", clean):
		frappe.throw(_("Selected project {0} does not exist.").format(clean))
	return clean


def _load_parked(user, for_update=False):
	raw = frappe.db.get_value(
		"DefaultValue", {"parent": user, "defkey": PARKED_DEFAULT_KEY}, "defvalue", for_update=for_update
	)
	try:
		items = json.loads(raw) if raw else []
	except ValueError:
		return []
	return items if isinstance(items, list) else []


def _save_parked(user, items):
	"""Kept in the database, as the running session is (sync_active_session): worked time that has
	not been logged yet must outlive a cache flush and never expire on its own."""
	value = json.dumps(items)
	if len(value.encode()) > MAX_PARKED_BYTES:
		frappe.throw(_("Too much is parked already. Close or discard a parked session first."))
	frappe.db.set_default(PARKED_DEFAULT_KEY, value, parent=user)
	frappe.db.commit()


def _start_session(user, start_ms, title, project="", nature="Work", block_name=None, lines=None, tasks=None):
	"""Makes this the running session and returns it as every device reads it back."""
	now_dt_ms = _now_ms(now_datetime())
	sync_active_session(
		session_data={
			"startTime": start_ms,
			"selectedNature": nature,
			"selectedProject": project,
			"trackerNotes": title,
			"trackerBlockName": block_name,
			"sessionNotesList": lines or [],
			"sessionTasks": tasks or [],
			"linesRev": now_dt_ms,
			"lastActivityTime": now_dt_ms,
			"lastUpdated": now_dt_ms,
			"status": "active",
		},
		user=user,
	)
	return get_active_session(user=user)


def get_parked_sessions_for_user(user):
	if not user or user == "Guest" or is_project_client(user):
		return []
	return _load_parked(user)


@frappe.whitelist()
def get_parked_sessions():
	user = _require_team_user()
	return _load_parked(user)


@frappe.whitelist(methods=["POST"])
def park_current_session(current_session=None):
	"""Parks the currently running session and stops the active clock
	without auto-starting a new session."""
	user = _require_team_user()
	cur = _parse_session_payload(current_session)
	now_dt = now_datetime()
	parked_item = _build_parked_item(cur, now_dt)

	with _parked_lock(user):
		items = _load_parked(user, for_update=True)
		items.insert(0, parked_item)
		_save_parked(user, items)
		sync_active_session(session_data=None, user=user)

	return {
		"parked_item": parked_item,
		"parked_sessions": items,
	}


@frappe.whitelist(methods=["POST"])
def park_and_start_session(
	current_session=None,
	new_title="Urgent Task",
	new_project=None,
	new_nature="Work",
):
	"""Parks the currently running session without closing/losing it,
	and immediately starts a fresh active session for the urgent task."""
	user = _require_team_user()
	clean_project = _existing_project(new_project)
	cur = _parse_session_payload(current_session)
	now_dt = now_datetime()
	now_ms = _now_ms(now_dt)
	parked_item = _build_parked_item(cur, now_dt)

	with _parked_lock(user):
		items = _load_parked(user, for_update=True)
		items.insert(0, parked_item)
		_save_parked(user, items)

		new_session = _start_session(
			user,
			now_ms,
			(new_title or "").strip() or "Urgent Task",
			project=clean_project or "",
			nature=new_nature or "Work",
		)

	return {
		"parked_item": parked_item,
		"parked_sessions": items,
		"active_session": new_session,
	}


@frappe.whitelist(methods=["POST"])
def resume_parked_session(park_id, current_session=None):
	"""Resumes a parked session as the active session.
	If another session is currently running, parks it first so nothing is lost."""
	user = _require_team_user()
	cur = _parse_session_payload(current_session)
	now_dt = now_datetime()
	now_ms = _now_ms(now_dt)

	with _parked_lock(user):
		items = _load_parked(user, for_update=True)
		target = next((x for x in items if x.get("park_id") == park_id), None)
		if not target:
			frappe.throw(_("Parked session not found or already closed."))

		# The time already worked (>= 60s) stays parked, to be closed on its own, rather than backdating
		# the start over what ran in between. Its log lines and finished tasks belong to that time and
		# stay with it; only the tasks still open go on, so nothing is logged twice.
		tasks = target.get("session_tasks") or []
		remaining = [x for x in items if x.get("park_id") != park_id]
		if int(target.get("elapsed_seconds") or 0) >= 60:
			kept = dict(target, session_tasks=[t for t in tasks if t.get("status") == "Completed"])
			remaining.insert(items.index(target), kept)
			tasks = [t for t in tasks if t.get("status") != "Completed"]
			lines = []
		else:
			lines = target.get("notes_list") or []
		if cur.get("is_tracking") and cur.get("start_time_ms"):
			remaining.insert(0, _build_parked_item(cur, now_dt))

		_save_parked(user, remaining)

		resumed = _start_session(
			user,
			now_ms,
			target.get("title") or "Resumed Session",
			project=target.get("project") or "",
			nature=target.get("task_nature") or "Work",
			block_name=target.get("block_name") or None,
			lines=lines,
			tasks=tasks,
		)

	return {
		"parked_sessions": remaining,
		"active_session": resumed,
	}


@frappe.whitelist(methods=["POST"])
def close_parked_session(park_id, session_date=None, from_time=None, to_time=None, notes=None, project=None, task_nature=None):
	"""Finalizes and logs a parked session into a Planned Work Block.
	Enforces temporal governance, project/block ownership, and
	PlannedWorkBlock.validate_no_overlapping_sessions()."""
	user = _require_team_user()

	with _parked_lock(user):
		items = _load_parked(user, for_update=True)
		target = next((x for x in items if x.get("park_id") == park_id), None)
		if not target:
			frappe.throw(_("Parked session not found or already closed."))

		try:
			s_date = str(getdate(session_date or target.get("session_date") or nowdate()))
			f_time = str(from_time or target.get("from_time") or "09:00:00").strip()[:8]
			t_time = str(to_time or target.get("parked_to_time") or now_datetime().strftime("%H:%M:%S")).strip()[:8]
			if len(f_time) == 5:
				f_time += ":00"
			if len(t_time) == 5:
				t_time += ":00"

			st = datetime.strptime(f"{s_date} {f_time}", "%Y-%m-%d %H:%M:%S")
			et = datetime.strptime(f"{s_date} {t_time}", "%Y-%m-%d %H:%M:%S")
		except (TypeError, ValueError):
			frappe.throw(_("Invalid session date or time format. Expected HH:MM or HH:MM:SS."), frappe.ValidationError)

		if et == st:
			frappe.throw(_("End time must be different from start time."), frappe.ValidationError)
		if et < st:
			et += timedelta(days=1)
		hours = max(0.02, round((et - st).total_seconds() / 3600.0, 2))

		eff_project = _existing_project(project if project is not None else target.get("project"))
		eff_nature = task_nature or target.get("task_nature") or "Work"

		block_name = target.get("block_name")
		if block_name and frappe.db.exists("Planned Work Block", block_name):
			block = frappe.get_doc("Planned Work Block", block_name)
			if block.status == "Cancelled":
				frappe.throw(_("Cannot log sessions onto a cancelled work block ({0}).").format(block_name), frappe.ValidationError)
			if block.employee != user and not can_change_others_time(user):
				frappe.throw(_("Not authorized to log sessions onto {0}.").format(block_name), frappe.PermissionError)
			if target.get("session_tasks"):
				_put_parked_tasks_on(block, target["session_tasks"])
				block.save(ignore_permissions=True)
		else:
			# Checked before the block is made; log_work_session checks the person closing it again
			check_timesheet_date_permission(s_date, user=user)
			block = frappe.new_doc("Planned Work Block")
			block.employee = user
			block.work_date = s_date
			block.start_time = f_time
			block.end_time = t_time
			block.duration_hours = hours
			block.project = eff_project
			block.task_nature = eff_nature
			block.unplanned = 1
			block.work_item_label = (notes or target.get("title") or "Logged Session").strip()
			block.deliverable_notes = block.work_item_label
			_put_parked_tasks_on(block, target.get("session_tasks"))
			block.insert(ignore_permissions=True)

		# The one path every session is logged through: midnight split, partner's copy, Task progress
		# and ERPNext Timesheet. The session running now is a different one and keeps running.
		log_work_session(
			block.name,
			from_time=f_time,
			to_time=t_time,
			hours=hours,
			session_date=s_date,
			notes=compose_wrap_note(notes or target.get("title") or "Session", target.get("notes_list")),
			logged_via="Stopwatch",
			keep_active_session=True,
		)

		remaining = [x for x in items if x.get("park_id") != park_id]
		_save_parked(user, remaining)
		return {
			"block_name": block.name,
			"hours": hours,
			"parked_sessions": remaining,
		}


@frappe.whitelist(methods=["POST"])
def discard_parked_session(park_id):
	user = _require_team_user()
	with _parked_lock(user):
		items = [x for x in _load_parked(user, for_update=True) if x.get("park_id") != park_id]
		_save_parked(user, items)
	return {"parked_sessions": items}
