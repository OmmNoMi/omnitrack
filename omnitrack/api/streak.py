# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

from datetime import timedelta
import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate
from omnitrack.permissions import can_access_user_data, is_project_client


def _get_target_hours():
	val = frappe.db.get_single_value("OmniTrack Settings", "min_hours_present")
	return flt(val) if flt(val) > 0 else 6.0


def get_protected_dates(user, start_date, end_date):
	"""Returns set of YYYY-MM-DD strings that are Holidays, Weekly Offs, or Approved Leaves."""
	protected = set()
	emp = None
	if frappe.db.exists("DocType", "Employee"):
		emp = frappe.db.get_value(
			"Employee",
			{"user_id": user, "status": "Active"},
			["name", "holiday_list", "company"],
			as_dict=True,
		)

	holiday_list = emp.get("holiday_list") if emp else None
	if not holiday_list and emp and emp.get("company") and frappe.db.exists("DocType", "Company"):
		holiday_list = frappe.db.get_value("Company", emp["company"], "default_holiday_list")

	if holiday_list and frappe.db.exists("DocType", "Holiday"):
		rows = frappe.get_all(
			"Holiday",
			filters={
				"parent": holiday_list,
				"holiday_date": ["between", [str(start_date), str(end_date)]],
			},
			pluck="holiday_date",
		)
		for d in rows:
			protected.add(str(getdate(d)))
	else:
		# Fallback when no HR Holiday List is configured: protect weekends (Sat/Sun)
		cur = getdate(start_date)
		end = getdate(end_date)
		while cur <= end:
			if cur.weekday() in (5, 6):
				protected.add(str(cur))
			cur += timedelta(days=1)

	if emp and frappe.db.exists("DocType", "Leave Application"):
		leaves = frappe.get_all(
			"Leave Application",
			filters={
				"employee": emp["name"],
				"status": "Approved",
				"docstatus": 1,
				"from_date": ["<=", str(end_date)],
				"to_date": [">=", str(start_date)],
			},
			fields=["from_date", "to_date"],
		)
		for lv in leaves:
			cur = max(getdate(lv["from_date"]), getdate(start_date))
			end = min(getdate(lv["to_date"]), getdate(end_date))
			while cur <= end:
				protected.add(str(cur))
				cur += timedelta(days=1)

	return protected


def _hours_by_day(user, start_date, end_date):
	rows = frappe.db.sql(
		"""
		SELECT s.session_date AS day, SUM(COALESCE(s.hours, 0)) AS total_hours
		FROM `tabOmniTrack Work Session` s
		INNER JOIN `tabPlanned Work Block` b ON b.name = s.parent
		WHERE b.employee = %s
		  AND COALESCE(b.status, '') != 'Cancelled'
		  AND COALESCE(s.task_nature, 'Work') NOT IN ('Break', '🌴 Leave', '🤒 Absent', 'Away')
		  AND s.session_date BETWEEN %s AND %s
		GROUP BY s.session_date
		""",
		(user, str(start_date), str(end_date)),
		as_dict=True,
	)
	out = {}
	for r in rows:
		if r.get("day"):
			out[str(getdate(r["day"]))] = flt(r.get("total_hours"))
	return out


def _tier_for_streak(streak):
	if streak <= 0:
		return 0
	if streak <= 2:
		return 1
	if streak <= 6:
		return 2
	if streak <= 14:
		return 3
	return 4


def get_nomi_streak_for_user(user=None, lookback_days=60):
	if not user or user == "Guest" or is_project_client(user):
		return None
	today = getdate(nowdate())
	days = max(1, min(365, int(lookback_days or 60)))
	start = today - timedelta(days=days)
	target_hours = _get_target_hours()

	protected = get_protected_dates(user, start, today)
	hours_map = _hours_by_day(user, start, today)

	today_str = str(today)
	today_hours = round(flt(hours_map.get(today_str, 0.0)), 2)
	is_holiday_or_off = today_str in protected
	fed_today = today_hours >= target_hours

	# Count consecutive completed working days going backwards from yesterday
	streak = 0
	missed_recent = False
	cur = today - timedelta(days=1)
	while cur >= start:
		d_str = str(cur)
		if d_str in protected:
			cur -= timedelta(days=1)
			continue
		if flt(hours_map.get(d_str, 0.0)) >= target_hours:
			streak += 1
			cur -= timedelta(days=1)
		else:
			missed_recent = True
			break

	if fed_today:
		streak += 1

	pref = frappe.db.get_default("omnitrack_show_nomi_streak", user)
	show_nomi = True if pref is None else str(pref) not in ("0", "false", "False")

	return {
		"streak": streak,
		"tier": _tier_for_streak(streak),
		"alive": streak > 0,
		"missed_recent": missed_recent and streak == 0,
		"fed_today": fed_today,
		"is_holiday_or_off": is_holiday_or_off,
		"today_hours": today_hours,
		"target_hours": target_hours,
		"show_nomi_streak": show_nomi,
	}


@frappe.whitelist()
def get_nomi_streak(user=None, lookback_days=60):
	caller = frappe.session.user
	if caller == "Guest" or is_project_client(caller):
		frappe.throw(_("Not authorized."), frappe.PermissionError)
	target = user or caller
	if target != caller and not can_access_user_data(target, caller):
		frappe.throw(_("Not authorized to view another user's streak."), frappe.PermissionError)
	return get_nomi_streak_for_user(user=target, lookback_days=lookback_days)


@frappe.whitelist()
def toggle_nomi_streak(enabled=True):
	user = frappe.session.user
	if user == "Guest" or is_project_client(user):
		frappe.throw(_("Login required"), frappe.PermissionError)
	on = str(enabled).lower() in ("1", "true", "yes") if not isinstance(enabled, bool) else enabled
	frappe.db.set_default("omnitrack_show_nomi_streak", "1" if on else "0", parent=user)
	return get_nomi_streak(user=user)
