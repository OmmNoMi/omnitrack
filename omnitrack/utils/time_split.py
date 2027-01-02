# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

"""Dividing one stretch of worked time between projects.

Two projects worked side by side share the real time: the shares add up to what was worked, so
an hour is never booked or billed twice. The shares are laid end to end over the same clock span,
because ERPNext refuses time logs of one person that overlap. Pure: no site is needed.
"""

from datetime import timedelta


def entry_minutes(hours):
	"""The whole minutes an entry holds. The page counts them the same way (splitMinutes.js)."""
	return int(round(float(hours or 0) * 60))


def cut_span(start, end, hours, minutes):
	"""[(start, end, hours)] for each share of `minutes`, end to end from `start` to `end`.

	The cuts fall in proportion over the span, which can be longer than the hours (a break was
	taken out), on whole minutes. Hours add up to exactly `hours`. Raises ValueError when the shares do not make up the entry."""
	total = entry_minutes(hours)
	if len(minutes) < 2 or any(m < 1 for m in minutes) or sum(minutes) != total:
		raise ValueError("shares must be at least a minute each and add up to the entry")
	span = end - start
	edges, done = [start], 0
	for m in minutes[:-1]:
		done += m
		at = start + span * (done / total)
		at = (at + timedelta(seconds=30)).replace(second=0, microsecond=0)
		edges.append(at)
	edges.append(end)
	if any(b <= a for a, b in zip(edges, edges[1:])):
		raise ValueError("the entry is too short to divide that way")
	# The running total is rounded, not each share, so rounding never piles up on the last one
	marks = [0.0] + [round(float(hours) * sum(minutes[:i]) / total, 2) for i in range(1, len(minutes))] + [round(float(hours), 2)]
	shares = [round(b - a, 2) for a, b in zip(marks, marks[1:])]
	return list(zip(edges, edges[1:], shares))
