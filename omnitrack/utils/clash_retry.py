# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

"""Two requests that change the same rows in the same moment."""

import functools
import random
import time

import frappe

ATTEMPTS = 8


def retry_on_clash(fn):
	"""Runs a request again when another one changed the same rows first.

	MariaDB refuses a locking read of a row that changed after the request's first read, so a
	second tab, or a colleague answering the same Meet, got a server error. Nothing was saved by
	the refused request, so it starts over. The caller's User row is held first on the new try:
	their own other requests then finish before anything is read. ``fn`` must not commit.
	"""

	@functools.wraps(fn)
	def wrapper(*args, **kwargs):
		# Called from a request that already does this: starting over is for the outer one
		if frappe.flags.retrying_on_clash:
			return fn(*args, **kwargs)
		frappe.flags.retrying_on_clash = True
		try:
			for attempt in range(ATTEMPTS):
				try:
					if attempt:
						frappe.db.get_value("User", frappe.session.user, "name", for_update=True)
					return fn(*args, **kwargs)
				except frappe.QueryDeadlockError:
					frappe.db.rollback()
					if attempt == ATTEMPTS - 1:
						raise
					time.sleep(random.uniform(0.02, 0.1) * (attempt + 1))
		finally:
			frappe.flags.retrying_on_clash = False

	return wrapper
