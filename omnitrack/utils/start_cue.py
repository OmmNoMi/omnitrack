# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

"""When to remind someone who has started nothing today. Needs no site.

The cue is the person's own habit: the time they usually start, learned from their last four
weeks. There is nothing to set up, and someone who does not log time is never reminded.
"""

import datetime
from statistics import median

LOOK_BACK_DAYS = 28
MIN_DAYS = 5  # fewer days than this is not a habit yet
WAIT_MINUTES = 15  # after the usual start, so a person who is on time never hears it
LATE_MINUTES = 30  # a job that runs late still reminds within this, then the day is left alone


def _date(value):
	return value if isinstance(value, datetime.date) else datetime.date.fromisoformat(str(value)[:10])


def usual_start(first_starts, today):
	"""The minute of the day this person usually starts, or None when today is not a usual day.

	``first_starts``: {date: minute of that day's first logged start}. The middle one, so one late
	evening does not move it. A weekday not worked once in four weeks is a day off."""
	today = _date(today)
	days = {_date(d): m for d, m in (first_starts or {}).items()}
	recent = {d: m for d, m in days.items() if 0 < (today - d).days <= LOOK_BACK_DAYS}
	if len(recent) < MIN_DAYS or today.weekday() not in {d.weekday() for d in recent}:
		return None
	return int(median(recent.values()))


def is_due(usual_minute, now_minute):
	"""Whether the reminder for this usual start goes out at this minute."""
	if usual_minute is None:
		return False
	return 0 <= now_minute - usual_minute - WAIT_MINUTES <= LATE_MINUTES
