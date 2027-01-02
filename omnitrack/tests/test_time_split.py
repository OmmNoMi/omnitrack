# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

"""Time divided between projects adds up to the time worked, and the parts never overlap.

No site, no DB: the helper is pure and loaded by path, so the mutation tests' copy is tested.
"""

import importlib.util
import os
import unittest
from datetime import datetime, timedelta

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("time_split_under_test", os.path.join(APP_DIR, "utils", "time_split.py"))
ts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ts)

TEN = datetime(2026, 12, 30, 10, 0)


class TestCutSpan(unittest.TestCase):
	def test_half_each(self):
		cuts = ts.cut_span(TEN, TEN + timedelta(hours=2), 2, [60, 60])
		eleven = TEN + timedelta(hours=1)
		self.assertEqual(cuts, [(TEN, eleven, 1.0), (eleven, TEN + timedelta(hours=2), 1.0)])

	def test_invariants_over_many_lengths(self):
		for total in range(6, 700, 7):
			for n in (2, 3, 6):
				for seconds in (0, 23):
					start = TEN + timedelta(seconds=seconds)
					end, hours = start + timedelta(minutes=total), round(total / 60, 2)
					minutes = [total // n] * (n - 1)
					minutes.append(total - sum(minutes))
					with self.subTest(total=total, n=n, seconds=seconds):
						cuts = ts.cut_span(start, end, hours, minutes)
						self.assertEqual(round(sum(c[2] for c in cuts), 2), hours)
						self.assertEqual((cuts[0][0], cuts[-1][1]), (start, end))
						for a, b in zip(cuts, cuts[1:]):
							self.assertEqual(a[1], b[0])
						for a, b, h in cuts:
							self.assertLess(a, b)
							self.assertGreater(h, 0)

	def test_a_break_inside_is_shared_in_proportion(self):
		"""10:00 to 13:00 holding 2 hours: half is an hour, over half of the clock."""
		cuts = ts.cut_span(TEN, TEN + timedelta(hours=3), 2, [60, 60])
		self.assertEqual(cuts[0][1], TEN + timedelta(minutes=90))
		self.assertEqual([c[2] for c in cuts], [1.0, 1.0])

	def test_refuses_what_does_not_make_up_the_entry(self):
		end = TEN + timedelta(hours=2)
		for minutes in ([120], [60, 59], [60, 61], [120, 0], [121, -1], []):
			with self.subTest(minutes=minutes), self.assertRaises(ValueError):
				ts.cut_span(TEN, end, 2, minutes)

	def test_past_midnight(self):
		start = datetime(2026, 12, 30, 23, 0)
		cuts = ts.cut_span(start, start + timedelta(hours=3), 3, [120, 60])
		self.assertEqual(cuts[1][0], datetime(2026, 12, 31, 1, 0))


if __name__ == "__main__":
	unittest.main()
