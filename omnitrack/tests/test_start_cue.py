# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

"""The reminder to start follows the person's own habit and stays quiet without one.

No site, no DB: the helper is pure and loaded by path, so the mutation tests' copy is tested.
"""

import datetime
import importlib.util
import os
import unittest

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("start_cue_under_test", os.path.join(APP_DIR, "utils", "start_cue.py"))
sc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sc)

MONDAY = datetime.date(2026, 10, 5)


def days(*agos, minute=540):
	return {str(MONDAY - datetime.timedelta(days=a)): minute for a in agos}


class TestUsualStart(unittest.TestCase):
	def test_the_middle_start_not_the_average(self):
		firsts = {**days(3, 4, 5, 7), **days(6, minute=1320)}
		self.assertEqual(sc.usual_start(firsts, MONDAY), 540)

	def test_no_habit_no_reminder(self):
		self.assertIsNone(sc.usual_start({}, MONDAY))
		self.assertIsNone(sc.usual_start(None, MONDAY))
		self.assertIsNone(sc.usual_start(days(3, 4, 5, 7), MONDAY))
		self.assertEqual(sc.usual_start(days(3, 4, 5, 6, 7), MONDAY), 540)

	def test_a_weekday_never_worked_is_a_day_off(self):
		self.assertIsNone(sc.usual_start(days(2, 3, 4, 5, 6), MONDAY))

	def test_only_the_last_four_weeks_count(self):
		self.assertIsNone(sc.usual_start(days(3, 4, 5, 7, 29), MONDAY))
		self.assertEqual(sc.usual_start(days(3, 4, 5, 7, 28), MONDAY), 540)
		self.assertIsNone(sc.usual_start(days(3, 4, 5, 7, 0), MONDAY))


class TestIsDue(unittest.TestCase):
	def test_the_window(self):
		due = [m for m in range(0, 1440) if sc.is_due(540, m)]
		self.assertEqual((due[0], due[-1]), (555, 585))
		self.assertFalse(sc.is_due(None, 555))


if __name__ == "__main__":
	unittest.main()
