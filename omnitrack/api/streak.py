# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.utils import flt, get_system_timezone, getdate, now_datetime, nowdate
from omnitrack.permissions import can_access_user_data, is_project_client
from omnitrack.utils.activity import is_away
from omnitrack.utils.session_time import counted_hours


def _cache_key(user, today):
	return f"omnitrack:nomi_streak_base:{user}:{today}"


def clear_nomi_streak_cache(doc=None, method=None, user=None):
	target = user
	if not target and doc is not None:
		target = doc if isinstance(doc, str) else getattr(doc, "employee", None)
	if not target:
		return
	today = getdate(nowdate())
	frappe.cache.delete_value(_cache_key(target, today))


def clear_streak_cache_for_leave(doc, method=None):
	"""An approved or cancelled leave changes which past days are protected. A Leave Application names
	an Employee; the streak is kept per user."""
	user = frappe.db.get_value("Employee", doc.employee, "user_id") if doc.get("employee") else None
	if user:
		clear_nomi_streak_cache(user=user)


def clear_all_streak_caches(doc=None, method=None):
	"""A Holiday List is shared by many people, so everyone's streak is worked out again."""
	frappe.cache.delete_keys("omnitrack:nomi_streak_base:")


def _get_target_hours():
	val = frappe.db.get_single_value("OmniTrack Settings", "min_hours_present")
	return flt(val) if flt(val) > 0 else 6.0


def get_protected_dates(user, start_date, end_date):
	"""Returns set of YYYY-MM-DD strings that are Holidays, Weekly Offs, or Approved Leaves."""
	protected = set()
	start_d = getdate(start_date)
	end_d = getdate(end_date)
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

	covered_ranges = []
	if holiday_list and frappe.db.exists("DocType", "Holiday"):
		hl_lists = [holiday_list]
		if frappe.db.exists("DocType", "Holiday List"):
			hl_meta = frappe.db.get_value(
				"Holiday List",
				holiday_list,
				["from_date", "to_date"],
				as_dict=True,
			)
			if hl_meta and hl_meta.get("from_date") and hl_meta.get("to_date"):
				covered_ranges.append((getdate(hl_meta["from_date"]), getdate(hl_meta["to_date"])))
			# Include any other overlapping Holiday List (e.g. previous calendar year in Jan)
			extra_lists = frappe.get_all(
				"Holiday List",
				filters={
					"name": ["!=", holiday_list],
					"from_date": ["<=", str(end_d)],
					"to_date": [">=", str(start_d)],
				},
				fields=["name", "from_date", "to_date"],
			)
			for extra in extra_lists:
				if extra.get("from_date") and extra.get("to_date"):
					# Only adopt extra lists if our primary list doesn't cover the full range
					if start_d < covered_ranges[0][0] or end_d > covered_ranges[0][1]:
						hl_lists.append(extra["name"])
						covered_ranges.append((getdate(extra["from_date"]), getdate(extra["to_date"])))

		rows = frappe.get_all(
			"Holiday",
			filters={
				"parent": ["in", hl_lists],
				"holiday_date": ["between", [str(start_d), str(end_d)]],
			},
			pluck="holiday_date",
		)
		for d in rows:
			protected.add(str(getdate(d)))

	# Weekend fallback (Sat/Sun) for any date not covered by a Holiday List range
	cur = start_d
	while cur <= end_d:
		is_covered = any(r_start <= cur <= r_end for r_start, r_end in covered_ranges)
		if not is_covered and cur.weekday() in (5, 6):
			protected.add(str(cur))
		cur += timedelta(days=1)

	if emp and frappe.db.exists("DocType", "Leave Application"):
		leaves = frappe.get_all(
			"Leave Application",
			filters={
				"employee": emp["name"],
				"status": "Approved",
				"docstatus": 1,
				"from_date": ["<=", str(end_d)],
				"to_date": [">=", str(start_d)],
			},
			fields=["from_date", "to_date"],
		)
		for lv in leaves:
			cur = max(getdate(lv["from_date"]), start_d)
			lv_end = min(getdate(lv["to_date"]), end_d)
			while cur <= lv_end:
				protected.add(str(cur))
				cur += timedelta(days=1)

	return protected


def _hours_by_day(user, start_date, end_date, now_dt=None):
	now_dt = now_dt or now_datetime()
	rows = frappe.db.sql(
		"""
		SELECT
			s.session_date,
			s.from_time,
			s.to_time,
			s.hours,
			s.task_nature,
			b.work_date,
			b.start_time,
			b.task_nature AS block_task_nature
		FROM `tabOmniTrack Work Session` s
		INNER JOIN `tabPlanned Work Block` b ON b.name = s.parent
		WHERE b.employee = %s
		  AND COALESCE(b.status, '') != 'Cancelled'
		  AND s.session_date BETWEEN %s AND %s
		""",
		(user, str(start_date), str(end_date)),
		as_dict=True,
	)
	out = {}
	for r in rows:
		nature = r.get("task_nature") or r.get("block_task_nature")
		if is_away(nature):
			continue
		day = r.get("session_date")
		if not day:
			continue
		day_key = str(getdate(day))
		hrs = counted_hours(r.get("work_date"), r.get("start_time"), [r], now_dt)
		out[day_key] = flt(out.get(day_key, 0.0)) + flt(hrs)
	return out


def _active_session_hours_today(user, today):
	from omnitrack.api.stopwatch import get_active_session

	active = get_active_session(user=user)
	if not active or not isinstance(active, dict):
		return 0.0
	if is_away(active.get("selectedNature")):
		return 0.0
	start_ms = flt(active.get("startTime") or 0)
	if start_ms <= 0:
		return 0.0
	# The site's day, not the server's: `today` is site time, and so is every logged session
	site_tz = ZoneInfo(get_system_timezone())
	now_ms = now_datetime().replace(tzinfo=site_tz).timestamp() * 1000.0
	today_start_ms = datetime.combine(today, datetime.min.time(), tzinfo=site_tz).timestamp() * 1000.0
	eff_start = max(start_ms, today_start_ms)
	if now_ms <= eff_start:
		return 0.0
	return (now_ms - eff_start) / 3600000.0


def _earliest_session_date(user):
	row = frappe.db.sql(
		"""
		SELECT MIN(s.session_date) AS first_day
		FROM `tabOmniTrack Work Session` s
		INNER JOIN `tabPlanned Work Block` b ON b.name = s.parent
		WHERE b.employee = %s
		  AND COALESCE(b.status, '') != 'Cancelled'
		""",
		(user,),
		as_dict=True,
	)
	first = row[0].get("first_day") if row else None
	return getdate(first) if first else None


def _tier_for_streak(streak):
	if streak <= 0:
		return 0
	if streak >= 5:
		return 5
	return int(streak)


def _compute_past_streak(user, today, earliest, target_hours, chunk_days, now_dt):
	"""Walk backwards from yesterday in chunk_days windows until a real miss or earliest_date."""
	if not earliest or earliest >= today:
		today_protected = get_protected_dates(user, today, today)
		return 0, False, (str(today) in today_protected)

	streak = 0
	missed_recent = False
	is_holiday_today = str(today) in get_protected_dates(user, today, today)

	chunk_end = today - timedelta(days=1)
	while chunk_end >= earliest:
		chunk_start = max(earliest, chunk_end - timedelta(days=chunk_days - 1))
		protected = get_protected_dates(user, chunk_start, chunk_end)
		hours_map = _hours_by_day(user, chunk_start, chunk_end, now_dt=now_dt)

		cur = chunk_end
		while cur >= chunk_start:
			d_str = str(cur)
			if d_str in protected:
				cur -= timedelta(days=1)
				continue
			if flt(hours_map.get(d_str, 0.0)) >= target_hours:
				streak += 1
				cur -= timedelta(days=1)
			else:
				missed_recent = True
				return streak, missed_recent, is_holiday_today

		chunk_end = chunk_start - timedelta(days=1)

	return streak, missed_recent, is_holiday_today


def get_nomi_streak_for_user(user=None, lookback_days=60):
	if not user or user == "Guest" or is_project_client(user):
		return None

	target_hours = _get_target_hours()
	pref = frappe.db.get_default("omnitrack_show_nomi_streak", user)
	show_nomi = True if pref is None else str(pref) not in ("0", "false", "False")

	if not show_nomi:
		return {
			"streak": 0,
			"tier": 0,
			"alive": False,
			"missed_recent": False,
			"fed_today": False,
			"is_holiday_or_off": False,
			"today_hours": 0.0,
			"target_hours": target_hours,
			"show_nomi_streak": False,
		}

	today = getdate(nowdate())
	now_dt = now_datetime()
	try:
		chunk_days = max(1, min(365, int(lookback_days or 60)))
	except (TypeError, ValueError):
		chunk_days = 60

	ckey = _cache_key(user, today)
	cached = frappe.cache.get_value(ckey)
	if isinstance(cached, dict) and "past_streak" in cached and flt(cached.get("target_hours")) == target_hours:
		past_streak = int(cached["past_streak"])
		missed_recent = bool(cached["missed_recent"])
		is_holiday_or_off = bool(cached["is_holiday_or_off"])
	else:
		earliest = _earliest_session_date(user)
		past_streak, missed_recent, is_holiday_or_off = _compute_past_streak(
			user, today, earliest, target_hours, chunk_days, now_dt
		)
		frappe.cache.set_value(
			ckey,
			{
				"past_streak": past_streak,
				"missed_recent": missed_recent,
				"is_holiday_or_off": is_holiday_or_off,
				"target_hours": target_hours,
			},
			expires_in_sec=3600,
		)

	today_str = str(today)
	today_map = _hours_by_day(user, today, today, now_dt=now_dt)
	today_total = flt(today_map.get(today_str, 0.0)) + _active_session_hours_today(user, today)
	today_hours = round(today_total, 2)
	fed_today = today_hours >= target_hours

	streak = past_streak + (1 if fed_today else 0)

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


def get_nomi_streak_for_dashboard(user):
	"""The streak is an extra: if it fails, only its card is missing, not the whole workstation."""
	try:
		return get_nomi_streak_for_user(user=user)
	except Exception:
		frappe.log_error(title="OmniTrack: Nomi streak failed")
		return None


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
	clear_nomi_streak_cache(user=user)
	return get_nomi_streak(user=user)
