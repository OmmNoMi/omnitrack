# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

"""Starting the next session without losing the last one.

Someone who finds a forgotten session wants to start the next one now and would discard the old
one to get there, and its hours with it. Here it is put aside instead, its time ended, and waits
to be logged or discarded later. Nothing is logged or discarded without the person.
"""

from datetime import datetime

import frappe
from frappe import _
from frappe.utils import cint, flt

from omnitrack.api.stopwatch import clean_session, get_active_session, sync_active_session
from omnitrack.utils.kept_session import claim_kept_session, read_kept_sessions, store_kept_session
from omnitrack.utils.session_lines import keep_newer_lines
from omnitrack.utils.session_parking import PARKED, is_parked, settle

# What omnitrack.api exports: the endpoints only
__all__ = ["keep_session_aside", "get_kept_sessions", "discard_kept_session"]


def _me():
	if frappe.session.user == "Guest":
		frappe.throw(_("Sign in to do this."), frappe.PermissionError)
	return frappe.session.user


@frappe.whitelist(methods=["POST"])
def keep_session_aside(session_data, end_ms=None):
	"""Ends the open session and keeps it to log later. ``end_ms`` is where its work ended, for
	one that was not parked yet. Returns ``active`` when another device already started the next
	session: that one goes on and is not ended here."""
	user = _me()
	sent = frappe.parse_json(session_data)
	if not isinstance(sent, dict) or not cint(flt(sent.get("startTime"))):
		frappe.throw(_("There is no session to keep."))

	# Held until this is written, so an edit arriving from another device waits its turn
	frappe.db.sql(
		"""SELECT name FROM `tabDefaultValue`
		   WHERE defkey = 'omnitrack_active_session' AND parent = %s FOR UPDATE""",
		(user,),
	)
	stored = get_active_session()
	session = clean_session(sent)
	session = settle(stored, keep_newer_lines(stored, session))
	if not is_parked(session):
		now_ms = int(datetime.now().timestamp() * 1000)
		end = cint(flt(end_ms)) or now_ms
		session.update(status=PARKED, endedAt=max(session["startTime"], min(end, now_ms)))
	store_kept_session(user, session)

	if stored and cint(flt(stored.get("startTime"))) != session["startTime"]:
		frappe.db.commit()
		return {"status": "kept", "session": session, "active": stored}
	# Ends the open one and commits both together
	sync_active_session(None)
	return {"status": "kept", "session": session, "active": None}


@frappe.whitelist()
def get_kept_sessions():
	"""The person's sessions put aside and not logged yet. One whose block is gone or cancelled
	is offered without it, so its time can still be logged."""
	user = _me()
	kept = read_kept_sessions(user)
	names = [s["trackerBlockName"] for s in kept if s.get("trackerBlockName")]
	usable = set(frappe.get_all(
		"Planned Work Block",
		filters={"name": ["in", names], "employee": user, "status": ["!=", "Cancelled"]},
		pluck="name",
	)) if names else set()
	for session in kept:
		if session.get("trackerBlockName") not in usable:
			session["trackerBlockName"] = None
	return kept


@frappe.whitelist(methods=["POST"])
def discard_kept_session(start_time):
	"""The person's own Discard: nothing is logged."""
	if not cint(flt(start_time)):
		frappe.throw(_("There is no session to discard."))
	claim_kept_session(_me(), start_time)
	return {"status": "discarded"}
