# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

"""Joining a Meet or huddle records the person's own time, once.

Each person has their own block, so each block carries its own attendance:

	Joined    in the Meet now; nothing is recorded yet
	Left      out of it, but a stopwatch covering the same time has not been saved yet
	Recorded  the time is on this block
	Covered   the whole time was already recorded somewhere else, so nothing was added

Only the minutes a person has not already recorded are added. A running stopwatch keeps
its own time: the Meet waits for it, then fills in whatever the stopwatch left out.
"""

import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.utils import flt, get_datetime, get_system_timezone, now_datetime
from omnitrack.api.stopwatch import TIMER_CLEARED_KEY, read_active_session
from omnitrack.api.timesheet import append_session_rows, refresh_after_logging
from omnitrack.permissions import check_timesheet_date_permission, is_project_client
from omnitrack.utils.clash_retry import retry_on_clash
from omnitrack.utils.session_time import _span

IN_PROGRESS = ("Joined", "Left")
SETTLED = ("Recorded", "Covered")
CLOSED_STATUSES = ("Cancelled", "Rescheduled")
MINUTE = timedelta(minutes=1)
# Opening the link hours ahead is a look at the room, not attendance
JOIN_EARLY = timedelta(minutes=15)
# Stop clears the stopwatch first and saves its session a moment later
TIMER_SAVE_SECONDS = 90


def slot_datetimes(row):
	"""(start, end) of a block's slot, the end on the next day when it runs past midnight."""
	start_dt = get_datetime(f"{row.get('work_date')} {row.get('start_time') or '00:00:00'}")
	end_dt = get_datetime(f"{row.get('work_date')} {row.get('end_time') or '23:59:59'}")
	if end_dt <= start_dt:
		end_dt += timedelta(days=1)
	return start_dt, end_dt


def _minute(dt):
	"""Sessions are kept to the minute, as the stopwatch does, so two that touch never overlap."""
	return get_datetime(dt).replace(second=0, microsecond=0)


def _lock_person(user):
	"""One recording at a time per person, or two Meets ending together would both see free time."""
	frappe.db.get_value("User", user, "name", for_update=True)


def _timer_start(user):
	"""When the person's running stopwatch started, in site time; None when none is running."""
	started = flt((read_active_session(user) or {}).get("startTime"))
	if started <= 0:
		return None
	return _minute(datetime.fromtimestamp(started / 1000.0, ZoneInfo(get_system_timezone())).replace(tzinfo=None))


def waits_for_timer(user, end):
	"""True while a stopwatch that began before `end` is running or is just being saved."""
	started = _timer_start(user)
	if started:
		return started < end
	return time.time() - flt(frappe.cache.hget(TIMER_CLEARED_KEY, user)) < TIMER_SAVE_SECONDS


def free_pieces(user, start, end):
	"""The parts of start..end, a minute or longer, that the person has no session for yet.

	Read with a lock: after waiting for another recording, a plain read could still show the
	time as free."""
	rows = frappe.db.sql(
		"""SELECT s.session_date, s.from_time, s.to_time
		FROM `tabOmniTrack Work Session` s
		JOIN `tabPlanned Work Block` b ON b.name = s.parent AND s.parenttype = 'Planned Work Block'
		WHERE b.employee = %s AND b.status != 'Cancelled' AND s.session_date BETWEEN %s AND %s
		FOR UPDATE""",
		(user, (start - timedelta(days=1)).date(), end.date()),
		as_dict=True,
	)
	pieces, cursor = [], start
	for s, e in sorted(span for span in map(_span, rows) if span):
		if s >= end:
			break
		# 23:59:59 is how a session that runs into midnight is stored
		if e.second == 59:
			e += timedelta(seconds=1)
		if s - cursor >= MINUTE:
			pieces.append((cursor, s))
		cursor = max(cursor, e)
	if end - cursor >= MINUTE:
		pieces.append((cursor, end))
	return pieces


def add_piece(doc, start, end, **session):
	"""Put start..end on the block. One that ends exactly at midnight stays on its own day."""
	hours = max(0.01, round((end - start).total_seconds() / 3600.0, 2))
	if end.date() > start.date() and end.time() == datetime.min.time():
		end -= timedelta(seconds=1)
	append_session_rows(
		doc, start.strftime("%Y-%m-%d"), start.strftime("%H:%M:%S"), end.strftime("%H:%M:%S"), hours=hours, **session
	)


def _window(doc):
	"""The attended minutes: inside the slot for a Meet, joined to left for a huddle."""
	slot_start, slot_end = slot_datetimes(doc.as_dict())
	left = get_datetime(doc.meet_left_at) if doc.meet_left_at else slot_end
	start = _minute(doc.meet_joined_at)
	if doc.meet_series_id:
		return max(start, _minute(slot_start)), min(_minute(left), slot_end)
	end = _minute(left)
	if end <= start:
		# A huddle is never lost for being short
		end = start
		start = end - MINUTE
		if start.date() < end.date():
			start, end = end, end + MINUTE
	return start, end


def record_attendance(block_name):
	"""Record a finished attendance on its block. Returns the block's attendance afterwards;
	"Left" means it still waits for the person's stopwatch and the minute job will retry."""
	user = frappe.db.get_value("Planned Work Block", block_name, "employee")
	_lock_person(user)
	doc = frappe.get_doc("Planned Work Block", block_name, for_update=True)
	if doc.meet_attendance not in IN_PROGRESS or not doc.meet_joined_at or doc.status in CLOSED_STATUSES:
		return doc.meet_attendance

	start, end = _window(doc)
	doc.flags.ignore_past_block_lock = True
	if doc.approval_status == "Approved" or end - start < MINUTE:
		# Approved time is final, and a click in and out is not attendance
		return _settle(doc, "Recorded" if doc.sessions else "")
	if waits_for_timer(user, end):
		return doc.meet_attendance

	try:
		check_timesheet_date_permission(start.date(), user=user)
	except (frappe.ValidationError, frappe.PermissionError):
		frappe.clear_messages()
		frappe.log_error(
			title="OmniTrack: Meet time not recorded",
			message=f"{start} to {end}: this day can no longer be logged.",
			reference_doctype="Planned Work Block",
			reference_name=doc.name,
		)
		return _settle(doc, "Recorded" if doc.sessions else "")

	if not doc.meet_series_id:
		# A huddle has no plan of its own: its slot is the time it really took
		if doc.sessions:
			start_slot = min(start, slot_datetimes(doc.as_dict())[0])
		else:
			start_slot = start
		doc.start_time = start_slot.strftime("%H:%M:%S")
		doc.end_time = end.strftime("%H:%M:%S")

	pieces = free_pieces(user, start, end)
	kind, _sep, title = (doc.work_item_label or "").partition(": ")
	notes = f"Meet: {title or kind}" if doc.meet_series_id else f"Huddle ({title or kind})"
	for piece_start, piece_end in pieces:
		add_piece(doc, piece_start, piece_end, notes=notes, logged_via="Stopwatch", task_nature="Work")
	doc.status = "Completed"
	state = _settle(doc, "Recorded" if doc.sessions else "Covered")
	if pieces:
		refresh_after_logging(doc)
	return state


def _settle(doc, state):
	doc.meet_attendance = state
	if not state:
		doc.meet_joined_at = doc.meet_left_at = None
	doc.save(ignore_permissions=True)
	return state


def _own_meet(block_name):
	user = frappe.session.user
	if user == "Guest" or is_project_client(user):
		frappe.throw(_("Not authorized for team Meets."), frappe.PermissionError)
	row = frappe.db.get_value("Planned Work Block", block_name, ["employee", "meet_series_id"], as_dict=True)
	# The same answer for someone else's Meet as for none, so names cannot be probed
	if not row or row.employee != user or not row.meet_series_id:
		frappe.throw(_("Meet not found."), frappe.PermissionError)
	return user


def _state(doc):
	waiting = doc.meet_attendance in IN_PROGRESS and waits_for_timer(doc.employee, slot_datetimes(doc.as_dict())[1])
	return {"ok": True, "block_name": doc.name, "attendance": doc.meet_attendance or "", "waiting_for_timer": waiting}


@frappe.whitelist(methods=["POST"])
@retry_on_clash
def join_meet(block_name):
	"""The caller joined their own Meet: their time counts from now, or from its start if later."""
	from omnitrack.api.meet import rsvp_meet

	user = _own_meet(block_name)
	now_dt = now_datetime()
	_lock_person(user)
	doc = frappe.get_doc("Planned Work Block", block_name, for_update=True)
	if doc.status in CLOSED_STATUSES:
		frappe.throw(_("This Meet is cancelled for you. Accept it first to join."))
	start_dt, end_dt = slot_datetimes(doc.as_dict())
	if end_dt <= now_dt:
		frappe.throw(_("This Meet has ended."))
	if doc.approval_status == "Approved" or doc.meet_attendance == "Joined":
		return _state(doc)
	if now_dt < start_dt - JOIN_EARLY:
		return {**_state(doc), "too_early": True}

	if any(r.user == user and r.rsvp_status != "Accepted" for r in doc.meet_participants or []):
		rsvp_meet(block_name, "Accepted")
		doc = frappe.get_doc("Planned Work Block", block_name, for_update=True)

	# Nobody is in two Meets at once: the one before ends here
	for other in frappe.get_all(
		"Planned Work Block",
		filters={"employee": user, "meet_attendance": "Joined", "meet_series_id": ["is", "set"], "name": ["!=", block_name]},
		pluck="name",
	):
		_leave(other, now_dt)

	if doc.meet_attendance != "Left":
		doc.meet_joined_at = now_dt
	doc.meet_attendance = "Joined"
	doc.meet_left_at = None
	doc.status = "In Progress"
	doc.save(ignore_permissions=True)
	return _state(doc)


def _leave(block_name, now_dt):
	doc = frappe.get_doc("Planned Work Block", block_name, for_update=True)
	if doc.meet_attendance == "Joined":
		doc.meet_attendance = "Left"
		doc.meet_left_at = now_dt
		doc.save(ignore_permissions=True)
		record_attendance(block_name)


@frappe.whitelist(methods=["POST"])
@retry_on_clash
def leave_meet(block_name):
	"""The caller left their own Meet: record their time up to now."""
	user = _own_meet(block_name)
	_lock_person(user)
	_leave(block_name, now_datetime())
	return _state(frappe.get_doc("Planned Work Block", block_name))


def record_finished_attendance(now_dt=None):
	"""Every minute: record the Meets and huddles that are over, and those that waited for a stopwatch."""
	from omnitrack.api.meet import _claim_reminder_slot, get_meet_settings

	now_dt = now_dt or now_datetime()
	grace = timedelta(seconds=get_meet_settings()["auto_close_grace_secs"])
	rows = frappe.get_all(
		"Planned Work Block",
		filters={"meet_attendance": ["in", IN_PROGRESS], "status": ["not in", CLOSED_STATUSES]},
		fields=["name", "work_date", "start_time", "end_time", "meet_attendance", "meet_series_id"],
		order_by="work_date asc, start_time asc",
	)
	recorded = []
	for row in rows:
		# A huddle may still be extended or ended by hand, so it gets the grace period
		over = slot_datetimes(row)[1] + (timedelta(0) if row.meet_series_id else grace)
		if row.meet_attendance == "Joined" and over > now_dt:
			continue
		if frappe.flags.in_test:
			frappe.db.savepoint("meet_attendance")
		try:
			if record_attendance(row.name) in SETTLED:
				recorded.append(row.name)
			if not frappe.flags.in_test:
				frappe.db.commit()
		except Exception as e:
			frappe.db.rollback(save_point="meet_attendance" if frappe.flags.in_test else None)
			if isinstance(e, frappe.QueryDeadlockError):
				# The person changed the block in this very moment; the next minute settles it
				continue
			# Tried again next minute, reported once an hour
			if _claim_reminder_slot(f"omnitrack:meet_attendance_failed:{row.name}"):
				frappe.log_error(
					title="OmniTrack: Meet time not recorded",
					reference_doctype="Planned Work Block",
					reference_name=row.name,
				)
				if not frappe.flags.in_test:
					frappe.db.commit()
	return recorded
