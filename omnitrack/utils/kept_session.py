# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

"""Sessions put aside so the next one could start: where they are stored, and how one is used up.

One DefaultValue row for each, its key naming the session's start, so putting the same session
aside twice keeps one copy and two devices never overwrite each other's list. Rows are read
straight from the table: a cached copy could show a session that was logged a moment ago.
"""

import json

import frappe
from frappe import _
from frappe.utils import cint, flt

PREFIX = "omnitrack_kept_session:"


def kept_key(start_time):
	return f"{PREFIX}{cint(flt(start_time))}"


def store_kept_session(user, session):
	"""Written with the caller's transaction, so the session is never in neither place."""
	frappe.defaults.set_default(kept_key(session.get("startTime")), json.dumps(session), user)


def read_kept_sessions(user):
	"""The person's own, oldest first."""
	rows = frappe.get_all(
		"DefaultValue",
		filters={"parent": user, "defkey": ["like", PREFIX.replace("_", r"\_") + "%"]},
		pluck="defvalue",
	)
	kept = []
	for row in rows:
		try:
			session = json.loads(row)
		except (TypeError, ValueError):
			continue
		if isinstance(session, dict) and session.get("startTime"):
			kept.append(session)
	return sorted(kept, key=lambda s: flt(s.get("startTime")))


def claim_kept_session(user, start_time):
	"""Takes the kept session for an entry being saved. The row goes with the save: a refused
	save rolls back and it is still there. One already taken is refused, so the same hours are
	never logged twice from two tabs."""
	if not cint(flt(start_time)):
		return
	key = kept_key(start_time)
	if not frappe.db.sql(
		"SELECT name FROM `tabDefaultValue` WHERE defkey = %s AND parent = %s FOR UPDATE", (key, user)
	):
		frappe.throw(_("This session was already logged or discarded. Nothing was saved again."))
	frappe.defaults.clear_default(key=key, parent=user)
