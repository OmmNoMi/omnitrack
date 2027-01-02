import json
import time
from datetime import datetime
import frappe
from frappe import _
from frappe.utils import add_days, flt, get_time, now_datetime, nowdate


def on_task_update(doc, method=None):
	settings = frappe.get_single("OmniTrack Settings")
	if not getattr(settings, "enable_push_notifications", True):
		return

	if doc.has_value_changed("status") or doc.has_value_changed("_assign") or doc.has_value_changed("allocated_to"):
		recipients = []
		if doc.get("_assign"):
			try:
				recipients.extend(json.loads(doc._assign))
			except Exception:
				pass
		if doc.get("allocated_to"):
			recipients.append(doc.allocated_to)

		title_subject = doc.get("subject") or doc.get("description") or doc.name
		for user in set(recipients):
			dispatch_push_notification(
				user=user,
				title=_("Task Updated: {0}").format(title_subject[:40]),
				message=_("Status changed to {0}").format(doc.status),
				action_url=f"/desk/{doc.doctype.lower().replace(' ', '-')}/{doc.name}"
			)


def dispatch_push_notification(user, title, message, action_url="/omnitrack", is_urgent=False, alert_type=""):
	"""
	Dispatches a notification to the target user across:
	1. Frappe Cloud Push Relay (APNs for iOS, FCM for Android)
	2. Desk Notification Log (persistent notification bell)
	3. Realtime WebSockets push (immediate in-app toast/modal)
	"""
	settings = frappe.get_single("OmniTrack Settings")

	# Leave-Aware Silencing
	if getattr(settings, "silence_push_on_leave", False) and not is_urgent:
		if frappe.db.exists("DocType", "Leave Application"):
			employee = frappe.db.get_value("Employee", {"user_id": user}, "name")
			if employee:
				today = nowdate()
				on_leave = frappe.db.exists("Leave Application", {
					"employee": employee,
					"docstatus": 1,
					"status": "Approved",
					"from_date": ["<=", today],
					"to_date": [">=", today]
				})
				if on_leave:
					return {"status": "silenced_leave"}

	pushed_via_relay = False
	# 1. Native Frappe Cloud Push Relay (APNs for iOS, FCM for Android)
	# Try project "omnitrack" first; fall back to "raven" if already configured on this site
	for proj in ("omnitrack", "raven"):
		try:
			from frappe.push_notification import PushNotification
			relay = PushNotification(proj)
			if relay.is_enabled():
				success = relay.send_notification_to_user(
					user_id=user,
					title=title,
					body=message,
					link=action_url,
					icon="/assets/omnitrack/icons/desktop_icons/solid/omnitrack.svg"
				)
				if success:
					pushed_via_relay = True
					break
		except Exception:
			pass

	# 2. Native Frappe Notification Log
	try:
		notification = frappe.new_doc("Notification Log")
		notification.for_user = user
		notification.subject = title
		notification.email_content = message
		notification.document_type = "Planned Work Block"
		notification.flags.ignore_permissions = True
		notification.insert()
	except Exception:
		pass

	# 3. Realtime socket event
	try:
		frappe.publish_realtime("omnitrack:timesheet_reminder", {
			"user": user,
			"title": title,
			"message": message,
			"action_url": action_url,
			"alert_type": alert_type or ""
		}, user=user)
	except Exception:
		pass

	return {"status": "dispatched", "user": user, "pushed_via_relay": pushed_via_relay}


# Mirrors src/utils/blockReminders.js. The job runs every minute but can run late, so each
# reminder has a range, and the cache key makes sure it goes out once.
REMINDER_LEAD_MIN = 10
REMINDER_START_GRACE_MIN = 5


def reminder_kind(minutes_until_start):
	if -REMINDER_START_GRACE_MIN <= minutes_until_start <= 0:
		return "start_on_time"
	if 0 < minutes_until_start <= REMINDER_LEAD_MIN:
		return "upcoming_10m"
	return None


def _block_label(b):
	"""The block's own title, as the app shows it (src/utils/blockTitle.js)."""
	given = (b.get("work_item_label") or "").strip()
	if given:
		return given
	for line in (b.get("deliverable_notes") or "").splitlines():
		if line.strip():
			return line.strip()
	return _("Planned block")


def dispatch_block_notification(user, title, message, action_url="/omnitrack", alert_type="upcoming_10m", block_name=None, actions=None, is_urgent=False):
	"""
	Dispatches an upcoming or on-time work block notification across:
	1. Frappe Cloud Push Relay (APNs / FCM) with action payload & alert_type
	2. Desk Notification Log (persistent notification bell)
	3. Realtime WebSockets push (`omnitrack:block_alert` & `omnitrack:timesheet_reminder`)
	"""
	settings = frappe.get_single("OmniTrack Settings")

	# Leave-Aware Silencing
	if getattr(settings, "silence_push_on_leave", False) and not is_urgent:
		if frappe.db.exists("DocType", "Leave Application"):
			employee = frappe.db.get_value("Employee", {"user_id": user}, "name")
			if employee:
				today = nowdate()
				on_leave = frappe.db.exists("Leave Application", {
					"employee": employee,
					"docstatus": 1,
					"status": "Approved",
					"from_date": ["<=", today],
					"to_date": [">=", today]
				})
				if on_leave:
					return {"status": "silenced_leave"}

	pushed_via_relay = False
	extra_data = {
		"alert_type": alert_type,
		"block_name": block_name,
		"actions": actions or []
	}

	# 1. Native Frappe Cloud Push Relay (APNs for iOS, FCM for Android)
	for proj in ("omnitrack", "raven"):
		try:
			from frappe.push_notification import PushNotification
			relay = PushNotification(proj)
			if relay.is_enabled():
				success = relay.send_notification_to_user(
					user_id=user,
					title=title,
					body=message,
					link=action_url,
					icon="/assets/omnitrack/icons/desktop_icons/solid/omnitrack.svg",
					data=extra_data
				)
				if success:
					pushed_via_relay = True
					break
		except Exception:
			pass

	# 2. Native Frappe Notification Log
	try:
		notification = frappe.new_doc("Notification Log")
		notification.for_user = user
		notification.subject = title
		notification.email_content = message
		notification.document_type = "Planned Work Block"
		notification.document_name = block_name
		notification.flags.ignore_permissions = True
		notification.insert()
	except Exception:
		pass

	# 3. Realtime socket events
	event_payload = {
		"user": user,
		"title": title,
		"message": message,
		"action_url": action_url,
		"alert_type": alert_type,
		"block_name": block_name,
		"actions": actions or []
	}
	try:
		frappe.publish_realtime("omnitrack:block_alert", event_payload, user=user)
		frappe.publish_realtime("omnitrack:timesheet_reminder", event_payload, user=user)
	except Exception:
		pass

	return {"status": "dispatched", "user": user, "pushed_via_relay": pushed_via_relay}


def check_upcoming_planned_block_reminders(test_now=None):
	"""
	Scheduled cron task running every minute.
	Scans today's planned blocks across active users and dispatches Google Calendar-style alerts:
	1. T-10m Warning: 10 minutes prior to scheduled start time (window: 8..11 minutes)
	2. T-0 On-Time Alert: At exact scheduled start time (window: -1..2 minutes)
	Deduplicates using Redis/frappe cache keys with 24h TTL.
	"""
	now_dt = test_now or now_datetime()
	today_str = now_dt.strftime("%Y-%m-%d") if hasattr(now_dt, "strftime") else nowdate()
	cur_time = now_dt.time()
	cur_mins = cur_time.hour * 60 + cur_time.minute

	blocks = frappe.get_all(
		"Planned Work Block",
		filters={
			"work_date": today_str,
			"status": ["in", ["Draft", "Planned"]],
			"start_time": ["is", "set"]
		},
		fields=["name", "employee", "start_time", "end_time", "work_item_label", "deliverable_notes", "status"]
	)

	alerts_10m = 0
	alerts_0m = 0

	for b in blocks:
		employee = b.get("employee")
		if not employee or employee in ("Administrator", "Guest"):
			# If employee is an admin/test user, still allow during testing if explicitly matched
			pass

		start_t = get_time(b.start_time)
		if not start_t:
			continue

		block_start_mins = start_t.hour * 60 + start_t.minute
		delta_mins = block_start_mins - cur_mins

		task_label = _block_label(b)[:50]
		start_hhmm = start_t.strftime("%H:%M")
		kind = reminder_kind(delta_mins)

		# 1. Before the start: one reminder, sent the first minute the block is within the lead.
		if kind == "upcoming_10m":
			cache_key_10m = f"omnitrack:notif_10m:{b.name}"
			if not frappe.cache.get_value(cache_key_10m):
				title = _("In {0} min: {1}").format(delta_mins, task_label)
				msg = _("Starts at {0}. Wrap up what you are on.").format(start_hhmm)
				action_url = f"/omnitrack?action=view_block&block={b.name}"
				dispatch_block_notification(
					user=employee,
					title=title,
					message=msg,
					action_url=action_url,
					alert_type="upcoming_10m",
					block_name=b.name,
					actions=[
						{"action": "view_block", "title": _("Open in calendar")}
					]
				)
				frappe.cache.set_value(cache_key_10m, "1", expires_in_sec=86400)
				alerts_10m += 1

		# 2. At the start, or a few minutes late when the job ran late. Tapping the alert opens
		# the block; only its Start session button starts one.
		elif kind == "start_on_time":
			cache_key_0m = f"omnitrack:notif_0m:{b.name}"
			if not frappe.cache.get_value(cache_key_0m):
				end_t = get_time(b.end_time) if b.get("end_time") else None
				time_desc = f"{start_hhmm} - {end_t.strftime('%H:%M')}" if end_t else start_hhmm
				title = _("Time to start: {0}").format(task_label)
				msg = _("Planned for {0}.").format(time_desc)
				action_url = f"/omnitrack?action=view_block&block={b.name}"
				dispatch_block_notification(
					user=employee,
					title=title,
					message=msg,
					action_url=action_url,
					alert_type="start_on_time",
					block_name=b.name,
					actions=[
						{"action": "start_now", "title": _("Start session")},
						{"action": "view_block", "title": _("Open in calendar")}
					]
				)
				frappe.cache.set_value(cache_key_0m, "1", expires_in_sec=86400)
				alerts_0m += 1

	return {
		"status": "success",
		"checked_blocks": len(blocks),
		"alerts_10m_sent": alerts_10m,
		"alerts_0m_sent": alerts_0m
	}



def _minute_of_day(value):
	t = get_time(value)
	return t.hour * 60 + t.minute


def _usual_starts(today):
	"""Each person's usual start today, from what they logged in the last four weeks. Kept for an
	hour: the job asks every minute."""
	from omnitrack.utils.start_cue import LOOK_BACK_DAYS, usual_start

	def read():
		firsts = {}
		for b in frappe.get_all(
			"Planned Work Block",
			filters={"work_date": ["between", [add_days(today, -LOOK_BACK_DAYS), add_days(today, -1)]], "actual_hours": [">", 0]},
			fields=["employee", "work_date", "start_time"],
			limit_page_length=0,
		):
			if b.employee and b.start_time is not None:
				days = firsts.setdefault(b.employee, {})
				day, minute = str(b.work_date), _minute_of_day(b.start_time)
				days[day] = min(minute, days.get(day, minute))
		usual = {user: usual_start(days, today) for user, days in firsts.items()}
		return {user: minute for user, minute in usual.items() if minute is not None}

	key = f"omnitrack:usual_starts:{today}"
	held = frappe.cache.get_value(key)
	if held is None:
		held = read()
		frappe.cache.set_value(key, held, expires_in_sec=3600)
	return held


def _has_started(user, today, now_minute):
	"""Whether the day needs no reminder: a timer is running, something is logged, or a planned
	block has reminded them already or is about to."""
	raw = frappe.db.get_value("DefaultValue", {"defkey": "omnitrack_active_session", "parent": user}, "defvalue")
	try:
		session = json.loads(raw) if raw else None
	except ValueError:
		session = None
	# A parked one is yesterday's forgotten timer: nothing is being timed
	if isinstance(session, dict) and session.get("status") == "active":
		return True
	for b in frappe.get_all(
		"Planned Work Block", filters={"employee": user, "work_date": today}, fields=["status", "start_time", "actual_hours"], limit_page_length=0
	):
		if flt(b.actual_hours) > 0 or b.status == "In Progress":
			return True
		if b.status in ("Draft", "Planned") and b.start_time and _minute_of_day(b.start_time) <= now_minute + 30:
			return True
	return False


def _is_public_holiday(user, today):
	"""A holiday on their Employee's Holiday List. Its weekly offs are left out: which weekdays a
	person works comes from what they log."""
	try:
		from erpnext.setup.doctype.employee.employee import get_holiday_list_for_employee
	except ImportError:
		return False
	employee = frappe.db.get_value("Employee", {"user_id": user, "status": "Active"}, "name")
	holidays = get_holiday_list_for_employee(employee, raise_exception=False) if employee else None
	return bool(holidays and frappe.db.exists("Holiday", {"parent": holidays, "holiday_date": today, "weekly_off": 0}))


def check_start_cues(test_now=None):
	"""
	Scheduled cron task running every minute.
	Once a day, shortly after the time a person usually starts, reminds them when no timer is
	running and nothing is logged yet (utils/start_cue.py). Silent on leave and holidays.
	"""
	from omnitrack.utils.start_cue import is_due

	if not frappe.db.get_single_value("OmniTrack Settings", "enable_push_notifications"):
		return {"sent": 0}
	now_dt = test_now or now_datetime()
	today = now_dt.strftime("%Y-%m-%d")
	now_minute = now_dt.hour * 60 + now_dt.minute
	sent = 0
	for user, usual in _usual_starts(today).items():
		if not is_due(usual, now_minute):
			continue
		key = f"omnitrack:start_cue:{today}:{user}"
		if frappe.cache.get_value(key) or _has_started(user, today, now_minute):
			continue
		if not frappe.db.get_value("User", user, "enabled") or _is_public_holiday(user, today):
			continue
		frappe.cache.set_value(key, "1", expires_in_sec=86400)
		dispatch_push_notification(
			user=user,
			title=_("No timer is running"),
			message=_("You usually start around {0}. Start one now?").format(f"{usual // 60:02d}:{usual % 60:02d}"),
			action_url="/omnitrack?action=start_cue",
			alert_type="start_cue",
		)
		sent += 1
	return {"sent": sent}


def check_active_timesheet_reminders():
	"""
	Scheduled cron task running every minute on Frappe Cloud.
	Scans all running active timesheets across users and sends server push alerts for:
	1. 30-Minute Inactivity (clock running, nothing recorded for 30m): asked once per quiet stretch
	2. Planned Block Overrun (active session has passed the planned block's scheduled end time),
	   at most every 30 minutes
	A session quiet for two hours is parked: its clock ends at the last activity, the alerts stop,
	and it waits for the person to log it or carry on (utils/session_parking.py).
	"""
	from omnitrack.utils.session_parking import idle_step, last_activity
	active_records = frappe.db.sql(
		"""SELECT parent as user, defvalue FROM `tabDefaultValue`
		   WHERE defkey = 'omnitrack_active_session' AND parent IS NOT NULL""",
		as_dict=True
	)
	if not active_records:
		return {"checked": 0, "alerts_sent": 0}

	now_dt = now_datetime()
	# The real clock: now_datetime() is the site's time zone, and read as the server's it put the
	# "now" hours ahead of the session's own times wherever the two differ
	now_ms = time.time() * 1000
	today_str = nowdate()
	cur_time = now_dt.time()
	cur_mins = cur_time.hour * 60 + cur_time.minute
	alerts_sent = 0
	parked = 0

	for r in active_records:
		user = r.get("user")
		raw = r.get("defvalue")
		if not user or not raw or user == "Guest":
			continue

		try:
			data = json.loads(raw) if isinstance(raw, str) else raw
		except Exception:
			continue

		if not isinstance(data, dict) or data.get("status") != "active":
			continue

		start_time = flt(data.get("startTime", 0))
		if start_time <= 0:
			continue

		# A start in the future is a broken clock, not a session
		if (now_ms - start_time) / 1000.0 < -300:
			continue

		step = idle_step(data, now_ms)
		if step == "park":
			_store_reminder_result(user, data, parked=True)
			parked += 1
			continue

		stamps = {}
		idle_mins = int(max(0, (now_ms - last_activity(data)) / 60000))

		# 1. 30-Minute Inactivity Alert
		if step == "ask":
			notes = (data.get("trackerNotes") or "Active Work").strip()[:50]
			title = _("OmniTrack: Are you still working?")
			msg = _("No notes logged for {0}m on '{1}'. Wrap up or continue your timesheet?").format(idle_mins, notes)
			dispatch_push_notification(user, title, msg, action_url="/omnitrack", alert_type="inactivity")
			stamps["lastInactivityAlertTime"] = int(now_ms)
			alerts_sent += 1

		# 2. Planned Block End / Overrun Alert
		bound_block_name = data.get("trackerBlockName")
		if bound_block_name:
			last_overrun_alert = flt(data.get("lastOverrunAlertTime", 0))
			mins_since_overrun_alert = int(max(0, (now_ms - last_overrun_alert) / 60000)) if last_overrun_alert else 999

			if mins_since_overrun_alert >= 30:
				block_data = frappe.db.get_value(
					"Planned Work Block",
					bound_block_name,
					["name", "work_date", "end_time", "work_item_label", "task_subject", "status"],
					as_dict=True
				)
				if block_data and block_data.status not in ("Completed", "Logged (Full)", "Logged (Over)", "Cancelled", "Missed"):
					if block_data.end_time and str(block_data.work_date or "") == today_str:
						end_t = get_time(block_data.end_time)
						if cur_time >= end_t:
							end_mins = end_t.hour * 60 + end_t.minute
							overdue_mins = max(0, cur_mins - end_mins)
							block_title = (block_data.work_item_label or block_data.task_subject or block_data.name)[:50]
							end_hhmm = end_t.strftime("%H:%M")
							title = _("OmniTrack: Planned Block Ended")
							if overdue_mins > 5:
								msg = _("Planned block '{0}' ended at {1} ({2}m overdue). Close timesheet or extend?").format(
									block_title, end_hhmm, overdue_mins
								)
							else:
								msg = _("Planned block '{0}' ended at {1}. Close timesheet or extend?").format(
									block_title, end_hhmm
								)

							dispatch_push_notification(user, title, msg, action_url="/omnitrack", alert_type="block_overrun")
							stamps["lastOverrunAlertTime"] = int(now_ms)
							alerts_sent += 1

		# Persist alert timestamps back so we throttle cleanly
		if stamps:
			_store_reminder_result(user, data, stamps=stamps)

	return {"checked": len(active_records), "alerts_sent": alerts_sent, "parked": parked}


def _store_reminder_result(user, seen, stamps=None, parked=False):
	"""Writes what the reminders decided onto the session as it is now, not as it was read.
	Sending a push takes time, and the person may have stopped, or written a line, meanwhile."""
	from omnitrack.api.stopwatch import rewrite_active_session
	from omnitrack.utils.session_parking import last_activity, park

	def change(current):
		if current.get("startTime") != seen.get("startTime") or current.get("status") != "active":
			return None
		if parked:
			return park(current) if last_activity(current) == last_activity(seen) else None
		return {**current, **stamps}

	try:
		rewrite_active_session(user, change)
	except Exception:
		frappe.log_error(title="OmniTrack session reminder not stored")


@frappe.whitelist()
def register_push_subscription(endpoint, p256dh=None, auth=None, fcm_token=None, device_type="Web Browser"):
	user = frappe.session.user
	token = fcm_token or endpoint
	existing = frappe.db.get_value("OmniTrack Push Subscription", {"user": user, "endpoint": endpoint}, "name")
	if existing:
		sub = frappe.get_doc("OmniTrack Push Subscription", existing)
		sub.is_active = 1
		sub.p256dh_key = p256dh or sub.p256dh_key
		sub.auth_key = auth or sub.auth_key
		sub.save(ignore_permissions=True)
	else:
		sub = frappe.new_doc("OmniTrack Push Subscription")
		sub.user = user
		sub.endpoint = endpoint
		sub.p256dh_key = p256dh
		sub.auth_key = auth
		sub.device_type = device_type
		sub.is_active = 1
		sub.insert(ignore_permissions=True)

	# Register with native Frappe Cloud push relay
	for proj in ("omnitrack", "raven"):
		try:
			from frappe.push_notification import subscribe
			subscribe(token, proj)
		except Exception:
			pass

	return {"status": "subscribed", "name": sub.name}


@frappe.whitelist()
def send_eod_timesheet_deficit_alerts():
	"""
	Pillar 5: End-of-Day Timesheet Deficit Notification.
	Runs around 17:30 - 18:30 daily. Scans active employees for timesheets < 8.0h today
	and sends gentle reminder push / notifications to complete their daily timesheet.
	"""
	today_str = nowdate()
	target_hours = 8.0

	# Get active users
	users = frappe.get_all(
		"User",
		filters={"enabled": 1, "user_type": "System User", "name": ["not in", ["Administrator", "Guest"]]},
		fields=["name", "full_name"]
	)

	alerts_dispatched = 0
	deficits = []

	for u in users:
		uname = u.name
		# Sum today's logged hours
		blocks = frappe.get_all(
			"Planned Work Block",
			filters={"employee": uname, "work_date": today_str},
			fields=["actual_hours"]
		)
		logged_h = sum(flt(b.get("actual_hours", 0)) for b in blocks)
		if logged_h < target_hours:
			deficit_h = round(target_hours - logged_h, 2)
			title = _("OmniTrack: EOD Timesheet Reminder")
			msg = _("You have logged {0}h of your {1}h daily goal today ({2}h remaining). Wrap up your timesheet before leaving!").format(
				logged_h, target_hours, deficit_h
			)
			dispatch_push_notification(uname, title, msg, action_url="/omnitrack")
			deficits.append({"user": uname, "logged_hours": logged_h, "deficit_hours": deficit_h})
			alerts_dispatched += 1

	return {
		"status": "success",
		"date": today_str,
		"alerts_dispatched": alerts_dispatched,
		"deficits": deficits
	}

