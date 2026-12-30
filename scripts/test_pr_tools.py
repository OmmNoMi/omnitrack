"""Tests for check_pr.py and release_notes.py: python3 -m unittest scripts.test_pr_tools"""

import unittest

from scripts.check_pr import TEMPLATE, problems
from scripts.release_notes import CHANGELOG, notes

FILLED = """## Issue

Closes #12

## What changed and why

Stop now works.

## Who it is for

Employees.

## Before and after

| | Before | After |
| --- | --- | --- |
| Stop | ![Stop, before](./a.png) | ![Stop, after](./b.png) |

## How to check it

1. Sign in as an employee and press Stop.

## Decisions to look at

None.

## Data changes

None.

## Checks

`npm run test:js` passes.

## Not done

None.
"""


class TestCheckPR(unittest.TestCase):
	def found(self, old="", new=""):
		self.assertIn(old, FILLED)
		return list(problems(FILLED.replace(old, new) if old else FILLED))

	def test_a_filled_description_passes(self):
		self.assertEqual(self.found(), [])
		self.assertEqual(list(problems(FILLED.replace("\n", "\r\n"))), [])

	def test_the_untouched_template_fails_every_section(self):
		left = list(problems(TEMPLATE.read_text()))
		for title in ("Issue", "Before and after", "Data changes", "Not done"):
			self.assertIn(f'"{title}" is not filled in.', left)

	def test_each_missing_part_is_named(self):
		for old, new, message in (
			("Closes #12", "See chat", "No issue named"),
			("Employees.", "<!-- Employees. -->", '"Who it is for"'),
			("1. Sign in", "Sign in", "no numbered steps"),
			("![Stop, before](./a.png) | ![Stop, after](./b.png)", "x | y", "No pictures"),
		):
			with self.subTest(message):
				left = self.found(old, new)
				self.assertEqual(len(left), 1, left)
				self.assertIn(message, left[0])

	def test_a_change_with_no_picture_must_say_why(self):
		table = "![Stop, before](./a.png) | ![Stop, after](./b.png)"
		self.assertEqual(self.found(table, "No picture, because only the server changed"), [])


class TestReleaseNotes(unittest.TestCase):
	def test_only_the_asked_version_comes_back(self):
		text = (
			"## [Unreleased]\n\nnew\n\n## [1.2.1] - 2026-09-17\n\nfixed\n\n## [1.2.0] - 2026-09-13\n\nold\n"
		)
		self.assertEqual(notes(text, "v1.2.1"), "fixed")
		self.assertEqual(notes(text, "v1.2.0"), "old")
		self.assertEqual(notes(text, "v1.2"), "")

	def test_the_real_changelog_can_be_read(self):
		self.assertTrue(notes(CHANGELOG.read_text(), "v1.2.1"))


if __name__ == "__main__":
	unittest.main()
