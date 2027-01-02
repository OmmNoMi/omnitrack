# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

"""Splitting one saved Work Session between the projects it was worked for."""

from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import cint, flt, get_datetime, nowdate

from omnitrack.api.timesheet import (
	_require_session_notes,
	_require_time_owner,
	create_timesheet_from_work_block,
	get_timesheet_sync_mode,
	sync_work_block_timesheet,
)
from omnitrack.services import MidnightSplitter
from omnitrack.utils import duration_hours, pad_time
from omnitrack.utils.activity import is_away
from omnitrack.utils.time_split import cut_span, entry_minutes

# What omnitrack.api exports: the endpoint only
__all__ = ["split_work_session"]

MAX_PARTS = 6


def _read_parts(parts):
	parts = frappe.parse_json(parts)
	if not isinstance(parts, list) or not all(isinstance(p, dict) for p in parts) or not 2 <= len(parts) <= MAX_PARTS:
		frappe.throw(_("Split the time between 2 to {0} projects.").format(MAX_PARTS))
	read = [
		{"project": (p.get("project") or "").strip(), "minutes": cint(p.get("minutes")), "notes": _require_session_notes(p.get("notes"))}
		for p in parts
	]
	if not all(p["project"] for p in read[1:]):
		frappe.throw(_("Choose a project for each part."))
	named = [p["project"] for p in read if p["project"]]
	if len(set(named)) != len(named):
		frappe.throw(_("Each project can be in the split once."))
	for project in named:
		if not frappe.db.exists("Project", project):
			frappe.throw(_("Project {0} was not found.").format(project))
	return read


def _clock(moment, closing=False):
	"""A time as stored. An end at midnight is the last second of its own day."""
	if closing and (moment.hour, moment.minute, moment.second) == (0, 0, 0):
		return "23:59:59"
	return moment.strftime("%H:%M:%S")


def _rows(start, end, hours, notes, like):
	"""Session rows for one part: two when it crosses midnight, as every other entry is saved."""
	day, start_t, end_t = str(start.date()), _clock(start), _clock(end, closing=True)
	if MidnightSplitter.is_overnight(start_t, end_t):
		return list(MidnightSplitter.split_session_rows(
			base_date=day, from_time=start_t, to_time=end_t, notes=notes, logged_via=like.logged_via, task_nature=like.task_nature,
		))
	return [{
		"session_date": day, "from_time": start_t, "to_time": end_t, "hours": hours,
		"notes": notes, "logged_via": like.logged_via, "task_nature": like.task_nature,
	}]


def _refuse_if_settled(doc):
	"""Time already approved, or billed on a Timesheet that may not change, stays as it is:
	the original could not be shortened there, and the new parts would count twice."""
	if doc.approval_status == "Approved":
		frappe.throw(_("This time is approved. Undo the approval first, then split it."))
	if doc.timesheet and frappe.db.get_value("Timesheet", doc.timesheet, "docstatus") == 1:
		from omnitrack.permissions import is_submitted_timesheet_amendment_allowed

		if not is_submitted_timesheet_amendment_allowed():
			frappe.throw(_("This time is on a submitted ERPNext Timesheet, which cannot be changed here."))


def _sync(name, call):
	try:
		return call()
	except Exception:
		# Kept on record: a Timesheet that silently never appears is lost time
		frappe.log_error(title="OmniTrack: Timesheet sync failed", reference_doctype="Planned Work Block", reference_name=name)


@frappe.whitelist(methods=["POST"])
def split_work_session(session_name, parts):
	"""Divide a saved Work Session between projects. `parts` is [{project, minutes, notes}]; the
	first stays on the entry itself, with its tasks and output, and each other one becomes an
	unplanned Work Session on its own project. The minutes must add up to the entry's."""
	block_name = frappe.db.get_value("OmniTrack Work Session", session_name, "parent")
	if not block_name:
		frappe.throw(_("Work session not found in work block."))
	# Locked, so a second press waits, then finds the entry already shorter and is refused
	doc = frappe.get_doc("Planned Work Block", block_name, for_update=True)
	_require_time_owner(doc)
	row = next((s for s in doc.sessions if s.name == session_name), None)
	if not row:
		frappe.throw(_("Work session not found in work block."))

	from omnitrack.permissions import check_timesheet_date_permission

	day = row.session_date or doc.work_date or nowdate()
	check_timesheet_date_permission(day, frappe.session.user)
	_refuse_if_settled(doc)
	if is_away(row.task_nature or doc.task_nature):
		frappe.throw(_("A break or time away has no project to split."))
	if row.from_time is None or row.to_time is None:
		frappe.throw(_("Set this entry's start and end first, then split it."))

	parts = _read_parts(parts)
	own = parts[0]["project"]
	if own != (doc.project or "") and (doc.project or len(doc.sessions) > 1):
		frappe.throw(_("The first part stays on this work block's own project."))

	start = get_datetime(f"{day} {pad_time(row.from_time)}")
	end = get_datetime(f"{day} {pad_time(row.to_time)}")
	if end <= start:
		end += timedelta(days=1)
	if sum(p["minutes"] for p in parts) != entry_minutes(row.hours):
		frappe.throw(_("The parts must add up to the {0} minutes of this entry. It may have changed: open it again.").format(entry_minutes(row.hours)))
	try:
		cuts = cut_span(start, end, flt(row.hours), [p["minutes"] for p in parts])
	except ValueError:
		frappe.throw(_("This entry is too short to split that way. Give each project at least a minute."))

	# The entry is shortened first, so its Timesheet never overlaps the new ones
	_shorten(doc, row, cuts[0], parts[0])
	_sync(doc.name, lambda: sync_work_block_timesheet(doc))
	created = [_book(doc, row, cut, part) for cut, part in zip(cuts[1:], parts[1:])]

	frappe.db.commit()
	return {"status": "success", "name": doc.name, "created": created}


def _shorten(doc, row, cut, part):
	_start, end, hours = cut
	row.to_time = _clock(end, closing=True)
	row.hours = hours
	row.notes = part["notes"]
	if part["project"] and not doc.project:
		doc.project = part["project"]
	# A block that only carries this entry shrinks with it; a planned block keeps its plan
	if doc.unplanned and len(doc.sessions) == 1:
		doc.end_time = row.to_time
		doc.duration_hours = duration_hours(doc.start_time, doc.end_time)
		doc.deliverable_notes = part["notes"]
	doc.flags.ignore_permissions = True
	doc.flags.ignore_past_block_lock = True
	doc.save()


def _book(doc, row, cut, part):
	start, end, hours = cut
	block = frappe.new_doc("Planned Work Block")
	block.update({
		"employee": doc.employee,
		"work_date": str(start.date()),
		"start_time": _clock(start),
		"end_time": _clock(end, closing=True),
		"duration_hours": hours,
		"actual_hours": hours,
		"variance_hours": 0.0,
		"project": part["project"],
		"deliverable_notes": part["notes"],
		"status": "Completed",
		"task_nature": row.task_nature or doc.task_nature,
		"unplanned": 1,
	})
	for r in _rows(start, end, hours, part["notes"], row):
		block.append("sessions", r)
	block.flags.ignore_permissions = True
	block.insert()
	if frappe.db.exists("DocType", "Timesheet") and get_timesheet_sync_mode() == "Immediate":
		_sync(block.name, lambda: create_timesheet_from_work_block(block.name))
	return block.name
