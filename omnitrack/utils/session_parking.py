# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

"""When a session left running is ended, and where. Needs no site.

A session with no activity for two hours is parked: its clock ends at the last activity, and it
waits for the person to log it, correct its end or carry on. Parking saves nothing and discards
nothing. The session keeps its start, title, log and tasks.

Stored on the session: ``status`` "parked", ``endedAt`` (ms, where its clock ended) and
``resumedFrom`` (the endedAt a person last answered with "still working").
"""

PARKED = "parked"
OPEN_STATUSES = ("active", PARKED)

ASK_AFTER_MINUTES = 30
PARK_AFTER_MINUTES = 120
SAME_END_MINUTES = 60

MINUTE_MS = 60 * 1000
SKEW_MS = 5 * MINUTE_MS  # clocks of a page and the server differ by less


def _ms(session, field):
	try:
		return int(float((session or {}).get(field) or 0))
	except (TypeError, ValueError):
		return 0


def is_answered(end_ms, resumed_ms):
	"""Whether "still working", said about the end ``resumed_ms``, was about this end too. A page
	and the server put one end a little apart (their clocks differ); two different ends are
	always more than PARK_AFTER_MINUTES apart, so within an hour it is the same one."""
	return bool(resumed_ms) and end_ms - resumed_ms <= SAME_END_MINUTES * MINUTE_MS


def is_open(session):
	"""A session that is recorded nowhere yet: running, or parked. Never start over one."""
	return isinstance(session, dict) and session.get("status") in OPEN_STATUSES


def is_parked(session):
	return isinstance(session, dict) and session.get("status") == PARKED


def last_activity(session):
	"""When the person last did something in it; its start when nothing was."""
	return max(_ms(session, "lastActivityTime"), _ms(session, "lastUpdated"), 0) or _ms(session, "startTime")


def session_end(session, now_ms):
	"""Where its time ends: where it was parked, or now. At least a minute after its start, as
	every stop has always saved it."""
	end = _ms(session, "endedAt") if is_parked(session) else int(now_ms)
	return max(end, _ms(session, "startTime") + MINUTE_MS)


def elapsed_seconds(session, now_ms):
	"""What its clock shows."""
	start = _ms(session, "startTime")
	if not start:
		return 0
	end = _ms(session, "endedAt") if is_parked(session) else int(now_ms)
	return max(0, int((end - start) / 1000))


def settle(stored, incoming):
	"""``incoming`` (the copy about to be stored) with its status settled against ``stored``.

	The stored copy decides. A page that never heard of the parking still sends "active", which
	does not restart the clock; and a laptop waking up parks its own old copy, which does not
	stop a session still running on the phone. Only a ``resumedFrom`` that answers the stored
	end does, which is the person's own "still working". With nothing stored for this session
	(its save was refused, or the cache was lost) the incoming copy is all there is."""
	same = isinstance(stored, dict) and _ms(stored, "startTime") == _ms(incoming, "startTime")
	source = stored if same else incoming
	resumed = max(_ms(source, "resumedFrom"), _ms(incoming, "resumedFrom"))
	end = _ms(source, "endedAt") if is_parked(source) else 0
	if end and not is_answered(end, resumed):
		return dict(incoming, status=PARKED, endedAt=end, resumedFrom=resumed)
	return dict(incoming, status="active", endedAt=0, resumedFrom=resumed)


def park(session):
	"""The session with its clock ended at the last activity."""
	return dict(session, status=PARKED, endedAt=max(last_activity(session), _ms(session, "startTime")))


def resume(session, now_ms):
	"""The person is still working: the clock runs again from the same start, no time lost."""
	resumed = max(_ms(session, "resumedFrom"), _ms(session, "endedAt"))
	return dict(session, status="active", endedAt=0, resumedFrom=resumed, lastActivityTime=int(now_ms), lastUpdated=int(now_ms))


def idle_step(session, now_ms):
	"""What a running session is due: "park", "ask" or None. Asked once per quiet stretch: a
	question after the last activity is still waiting for its answer. A question stamped in the
	future was never asked then (an older version stamped it in the wrong time zone)."""
	if not isinstance(session, dict) or session.get("status") != "active":
		return None
	last = last_activity(session)
	idle = (int(now_ms) - last) / MINUTE_MS
	if idle >= PARK_AFTER_MINUTES:
		return "park"
	asked = _ms(session, "lastInactivityAlertTime")
	waiting = last < asked <= int(now_ms) + SKEW_MS
	if idle >= ASK_AFTER_MINUTES and not waiting:
		return "ask"
	return None
