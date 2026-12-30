# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

"""A refused Stop never loses a session, and an older copy of its log never replaces a newer one.

A session from 23:45 to 00:35 was lost: Stop cleared it on the server first, then the save was
refused for having 6 words, because the lines written during it had been overwritten by an older
copy of the log. The page now counts words the way the server does and asks before stopping,
the server copy stays until a save succeeds, and the server keeps the newer log.

No site, no DB: the helpers are pure and loaded by path, so the mutation tests' copy is tested.
"""

import ast
import importlib.util
import json
import os
import unittest

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(name, *parts):
	spec = importlib.util.spec_from_file_location(name, os.path.join(APP_DIR, *parts))
	mod = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(mod)
	return mod


session_lines = load("session_lines", "utils", "session_lines.py")
validators = load("validators", "utils", "validators.py")
STOPWATCH = open(os.path.join(APP_DIR, "api", "stopwatch.py")).read()
TIMESHEET = open(os.path.join(APP_DIR, "api", "timesheet.py")).read()
VALIDATORS = open(os.path.join(APP_DIR, "utils", "validators.py")).read()
CASES = json.load(open(os.path.join(APP_DIR, "tests", "fixtures", "session_words.json")))


def copy(rev, lines, start=1000):
	return {"startTime": start, "trackerNotes": "Title", "sessionNotesList": lines, "sessionTasks": [], "linesRev": rev, "lastActivityTime": 5}


class TestSessionWords(unittest.TestCase):
	def test_counted_as_the_page_counts_them(self):
		"""src/utils/sessionWords.js is checked against the same cases (scripts/check_session_lines.mjs)."""
		for text, expected in CASES:
			self.assertEqual(validators.count_session_words(text), expected, text)

	def test_the_refusal_is_one_short_sentence(self):
		self.assertIn('_("Describe what you did in at least {0} words (you wrote {1}).")', VALIDATORS)
		self.assertNotIn("across all industries.\"", VALIDATORS)


class TestKeepNewerLines(unittest.TestCase):
	def test_an_older_copy_keeps_the_stored_log(self):
		stored, incoming = copy(200, ["one", "two", "three"]), copy(100, ["one"])
		incoming["lastActivityTime"] = 9
		kept = session_lines.keep_newer_lines(stored, incoming)
		self.assertEqual(kept["sessionNotesList"], ["one", "two", "three"])
		self.assertEqual(kept["linesRev"], 200)
		# Everything else still comes from the write
		self.assertEqual(kept["lastActivityTime"], 9)

	def test_a_newer_or_equal_copy_is_stored(self):
		for rev in (200, 300):
			incoming = copy(rev, ["one"])
			self.assertIs(session_lines.keep_newer_lines(copy(200, ["one", "two"]), incoming), incoming)

	def test_a_different_session_or_none_stored_is_stored(self):
		incoming = copy(1, ["new"], start=2000)
		self.assertIs(session_lines.keep_newer_lines(copy(900, ["old"]), incoming), incoming)
		self.assertIs(session_lines.keep_newer_lines(None, incoming), incoming)

	def test_every_sync_goes_through_it(self):
		self.assertIn('"linesRev": int(flt(session_data.get("linesRev") or 0)),', STOPWATCH)
		merge = STOPWATCH.index("clean_data = keep_newer_lines(get_active_session(user=target_user), clean_data)")
		self.assertLess(merge, STOPWATCH.index('frappe.cache.hset("omnitrack:active_session", target_user, clean_data)'))

	def test_both_saves_clear_the_session_themselves(self):
		"""The page no longer clears it before saving; a save that succeeds does."""
		body = STOPWATCH[STOPWATCH.index("def quick_timer_punch("):STOPWATCH.index("def sync_active_session(")]
		self.assertIn("sync_active_session(None, logged=True)", body)
		body = TIMESHEET[TIMESHEET.index("def log_work_session("):]
		self.assertIn("sync_active_session(None, logged=True)", body[:body.find("\ndef ", 1)])


def _is_session_write(node):
	"""A call that changes the running session: its cache hash or its stored default."""
	if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
		return False
	if node.func.attr not in ("hset", "hdel", "set_default", "clear_default", "add_default"):
		return False
	return any(isinstance(a, ast.Constant) and a.value in ("omnitrack:active_session", "omnitrack_active_session") for a in node.args)


def unguarded_session_writes(source):
	"""Lines that change the running session outside a function handed to write_active_session."""
	tree = ast.parse(source)
	guarded = set()
	for outer in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)):
		handed = {
			c.args[1].id for c in ast.walk(outer)
			if isinstance(c, ast.Call) and getattr(c.func, "id", "") == "write_active_session"
			and len(c.args) > 1 and isinstance(c.args[1], ast.Name)
		}
		for inner in ast.walk(outer):
			if isinstance(inner, ast.FunctionDef) and inner is not outer and inner.name in handed:
				guarded.update(id(n) for n in ast.walk(inner))
		# Reading fills an empty cache from the stored copy; it changes nothing
		if outer.name in ("get_active_session", "read_active_session"):
			guarded.update(id(n) for n in ast.walk(outer))
	return [n.lineno for n in ast.walk(tree) if _is_session_write(n) and id(n) not in guarded]


class TestOneWriterAtATime(unittest.TestCase):
	"""Two syncs of one session that landed together clashed in the database, and the clash inside
	a Stop undid the session just logged. Every write goes through write_active_session."""

	def test_every_write_goes_through_the_one_writer(self):
		found = {}
		for folder, dirs, files in os.walk(APP_DIR):
			dirs[:] = [d for d in dirs if d not in ("tests", "public", "node_modules", "__pycache__")]
			for name in files:
				if name.endswith(".py") and not name.startswith("test_"):
					path = os.path.join(folder, name)
					with open(path, encoding="utf-8") as f:
						lines = unguarded_session_writes(f.read())
					if lines:
						found[os.path.relpath(path, APP_DIR)] = lines
		self.assertEqual(found, {}, "Hand the write to write_active_session (api/stopwatch.py)")

	def test_the_check_sees_a_write_outside_it(self):
		self.assertEqual(unguarded_session_writes('def f():\n\tfrappe.cache.hset("omnitrack:active_session", u, d)'), [2])

	def test_the_writer_starts_from_a_fresh_view_and_holds_the_person(self):
		body = STOPWATCH[STOPWATCH.index("def write_active_session("):STOPWATCH.index("def stamp_active_session(")]
		order = [body.index(part) for part in ("\tfrappe.db.commit()\n\tfor attempt", "for_update=True", "result = write()", "return result")]
		self.assertEqual(order, sorted(order))
		self.assertIn("except frappe.QueryDeadlockError:", body)


class TestComposeWrapNote(unittest.TestCase):
	"""An assistant's Stop or Switch saves a session as the page does: its title, its log lines,
	then the last line. It once saved only what the assistant sent, and the log was gone."""

	def test_same_notes_as_the_page(self):
		# The same cases scripts/check_fac_tools.mjs runs through composeWrapNote
		cases = json.load(open(os.path.join(APP_DIR, "tests", "fixtures", "wrap_notes.json")))
		for c in cases:
			self.assertEqual(session_lines.compose_wrap_note(c["title"], c["lines"], c["last"]), c["want"], c)


if __name__ == "__main__":
	unittest.main()
