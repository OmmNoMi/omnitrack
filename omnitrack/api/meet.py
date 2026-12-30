# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

import json
import uuid
from datetime import datetime, timedelta
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import frappe
from frappe import _
from frappe.utils import flt, get_datetime, get_system_timezone, getdate, now_datetime, nowdate
from omnitrack.api.meet_attendance import IN_PROGRESS, _lock_person, _timer_start, add_piece, free_pieces, slot_datetimes, waits_for_timer
from omnitrack.api.timesheet import refresh_after_logging
from omnitrack.notifications import dispatch_block_notification
from omnitrack.permissions import (
	can_access_user_data,
	check_plan_date,
	check_timesheet_date_permission,
	is_project_client,
)
from omnitrack.utils.clash_retry import retry_on_clash

REMINDER_SENT_PREFIX = "omnitrack:meet_reminder_sent:"
ALLOWED_RECURRENCE = ("None", "Daily", "Weekly", "Bi-Weekly")
# A repeating Meet makes one block per person per date, so a series stops at whichever comes first
MAX_OCCURRENCES = 20
MAX_REPEAT_DAYS = 60
UPCOMING_LIMIT = 20
ALLOWED_RSVP = ("Pending", "Accepted", "Declined", "Tentative")
ALLOWED_CANCEL_REASONS = (
	"Client No-Show",
	"Client Requested Reschedule",
	"Dependency Blocked",
	"Internal Priority Shift",
	"Meeting Cancelled",
	"Other",
)


def _require_team_user():
	user = frappe.session.user
	if user == "Guest" or is_project_client(user):
		frappe.throw(_("Not authorized for team Meets."), frappe.PermissionError)
	return user


def _validate_url(url):
	clean = (url or "").strip()
	if not clean:
		return ""
	parsed = urlparse(clean)
	if parsed.scheme not in ("http", "https") or not parsed.netloc:
		frappe.throw(_("Meet Join URL must be a valid https:// or http:// URL"), frappe.ValidationError)
	return clean


def _safe_display_url(url):
	clean = (url or "").strip()
	if not clean:
		return ""
	parsed = urlparse(clean)
	if parsed.scheme in ("http", "https") and parsed.netloc:
		return clean
	return ""


def _claim_reminder_slot(rkey):
	"""Atomic set-if-absent so two cron workers in the same minute never double-send."""
	try:
		full_key = frappe.cache.make_key(rkey)
		return bool(frappe.cache.set(full_key, "1", ex=3600, nx=True))
	except Exception:
		if frappe.cache.get_value(rkey):
			return False
		frappe.cache.set_value(rkey, "1", expires_in_sec=3600)
		return True


def detect_meet_provider(url):
	clean = (url or "").strip()
	if not clean:
		return ""
	host = (urlparse(clean).hostname or "").lower()
	if "meet.google.com" in host:
		return "Google Meet"
	if "zoom.us" in host or "zoom.com" in host:
		return "Zoom"
	if "teams.microsoft.com" in host or "teams.live.com" in host:
		return "Microsoft Teams"
	if "webex.com" in host:
		return "Webex"
	return "Meet Link"


def get_meet_settings():
	settings = frappe.get_cached_doc("OmniTrack Settings")
	raw_presets = getattr(settings, "meet_preset_durations", None) or "15, 30, 45"
	presets = []
	for part in str(raw_presets).split(","):
		part = part.strip()
		if part.isdigit():
			val = max(5, min(240, int(part)))
			if val not in presets:
				presets.append(val)
	if not presets:
		presets = [15, 30, 45]
	grace = int(getattr(settings, "meet_auto_close_grace_secs", None) or 1800)
	lead = int(getattr(settings, "meet_reminder_lead_mins", None) or 10)
	return {
		"default_name": getattr(settings, "virtual_room_name", None) or "Team Meet",
		"default_url": _safe_display_url(getattr(settings, "virtual_room_url", None) or ""),
		"preset_durations": presets,
		"auto_close_grace_secs": max(60, grace),
		"reminder_lead_mins": max(1, min(120, lead)),
		"default_billable_clients": bool(getattr(settings, "meet_default_billable_clients", 1)),
	}


def resolve_meet_link(project=None, organizer=None, custom_url=None, custom_dial_in=None):
	"""Hierarchical meeting link resolution (most specific wins):
	1. Meet's own pasted link
	2. Project policy line (OmniTrack Project Policy)
	3. Client line (OmniTrack Workspace.meeting_lines)
	4. Organiser's personal Meet link
	5. Team default (OmniTrack Settings.virtual_room_url)
	"""
	c_url = _validate_url(custom_url)
	c_dial = (custom_dial_in or "").strip()
	if c_url:
		return {
			"url": c_url,
			"dial_in": c_dial,
			"source_label": "Custom link",
			"provider": detect_meet_provider(c_url),
		}

	clean_project = (project or "").strip() or None
	if clean_project:
		# 2. Project line on OmniTrack Project Policy
		settings = frappe.get_cached_doc("OmniTrack Settings")
		for row in getattr(settings, "project_timesheet_policies", None) or []:
			if getattr(row, "project", None) == clean_project and getattr(row, "meeting_url", None):
				u = _safe_display_url(row.meeting_url)
				if u:
					return {
						"url": u,
						"dial_in": c_dial or (getattr(row, "meeting_dial_in", None) or "").strip(),
						"source_label": f"{clean_project} — Project line",
						"provider": detect_meet_provider(u),
					}

		# 3. Client line on OmniTrack Workspace (linked via Project.customer)
		if frappe.db.exists("DocType", "Project") and frappe.db.exists("DocType", "OmniTrack Workspace"):
			customer = frappe.db.get_value("Project", clean_project, "customer")
			if customer:
				ws_name = frappe.db.get_value("OmniTrack Workspace", {"linked_customer": customer}, "name")
				if ws_name:
					ws = frappe.get_doc("OmniTrack Workspace", ws_name)
					lines = list(getattr(ws, "meeting_lines", None) or [])
					chosen = next((ln for ln in lines if ln.is_default and _safe_display_url(ln.join_url)), None)
					if not chosen:
						chosen = next((ln for ln in lines if _safe_display_url(ln.join_url)), None)
					if chosen:
						u = _safe_display_url(chosen.join_url)
						return {
							"url": u,
							"dial_in": c_dial or (chosen.dial_in or "").strip(),
							"source_label": f"{ws.workspace_name} — {chosen.label}",
							"provider": detect_meet_provider(u),
						}

	# 4. Organiser's personal room
	if organizer:
		p_url = _safe_display_url(frappe.db.get_default("omnitrack_personal_meet_url", organizer) or "")
		p_dial = (frappe.db.get_default("omnitrack_personal_meet_dial_in", organizer) or "").strip()
		if p_url:
			return {
				"url": p_url,
				"dial_in": c_dial or p_dial,
				"source_label": "Personal Meet link",
				"provider": detect_meet_provider(p_url),
			}

	# 5. Team default
	cfg = get_meet_settings()
	if cfg["default_url"]:
		return {
			"url": cfg["default_url"],
			"dial_in": c_dial,
			"source_label": "Team default",
			"provider": detect_meet_provider(cfg["default_url"]),
		}

	return {
		"url": "",
		"dial_in": c_dial,
		"source_label": "No Meet link configured",
		"provider": "",
	}


@frappe.whitelist()
def preview_meet_link(project=None, custom_url=None, custom_dial_in=None):
	user = _require_team_user()
	clean_project = (project or "").strip() or None
	if clean_project:
		if not frappe.db.exists("Project", clean_project):
			frappe.throw(_("Selected project does not exist."))
		if not frappe.has_permission("Project", "read", clean_project, user=user):
			frappe.throw(_("Not permitted to access project {0}.").format(clean_project), frappe.PermissionError)
	return resolve_meet_link(
		project=clean_project,
		organizer=user,
		custom_url=custom_url,
		custom_dial_in=custom_dial_in,
	)


@frappe.whitelist()
def save_personal_meet_url(join_url="", dial_in=""):
	user = _require_team_user()
	clean_url = _validate_url(join_url)
	clean_dial = (dial_in or "").strip()
	frappe.db.set_default("omnitrack_personal_meet_url", clean_url, parent=user)
	frappe.db.set_default("omnitrack_personal_meet_dial_in", clean_dial, parent=user)
	return {
		"personal_meet_url": clean_url,
		"personal_meet_dial_in": clean_dial,
		"provider": detect_meet_provider(clean_url),
	}


def _parse_list(val):
	if not val:
		return []
	if isinstance(val, str):
		try:
			parsed = json.loads(val)
			return parsed if isinstance(parsed, list) else [x.strip() for x in val.split(",") if x.strip()]
		except Exception:
			return [x.strip() for x in val.split(",") if x.strip()]
	return list(val)


def _expand_occurrence_dates(base_date, recurrence, repeat_until):
	"""The dates a Meet falls on, and whether the series was cut short of repeat_until."""
	d0 = getdate(base_date)
	if recurrence not in ALLOWED_RECURRENCE or recurrence == "None" or not repeat_until:
		return [d0], False
	until_raw = getdate(repeat_until)
	if until_raw < d0:
		frappe.throw(_("Repeat until date cannot be before start date."), frappe.ValidationError)
	until = min(until_raw, d0 + timedelta(days=MAX_REPEAT_DAYS))
	step = 1 if recurrence == "Daily" else (7 if recurrence == "Weekly" else 14)
	dates = []
	cur = d0
	while cur <= until and len(dates) < MAX_OCCURRENCES:
		dates.append(cur)
		cur += timedelta(days=step)
	return dates, cur <= until_raw


def _default_billing_status(project):
	cfg = get_meet_settings()
	if project and cfg["default_billable_clients"] and frappe.db.exists("DocType", "Project"):
		if frappe.db.get_value("Project", project, "customer"):
			return "Unbilled"
	return "Non-Billable"


def _to_site_slot(occ_d, s_time, dur_secs, src_tz, site_tz):
	src_start = datetime.strptime(f"{occ_d} {s_time}", "%Y-%m-%d %H:%M:%S").replace(tzinfo=src_tz)
	src_end = src_start + timedelta(seconds=dur_secs)
	site_start = src_start.astimezone(site_tz)
	site_end = src_end.astimezone(site_tz)
	return (
		site_start.strftime("%Y-%m-%d"),
		site_start.strftime("%H:%M:%S"),
		site_end.strftime("%H:%M:%S"),
	)


def _meet_times(work_date, start_time, end_time, duration_mins, timezone):
	"""When a Meet is, in its own time zone: tz_name, src_tz, site_tz, work_date, start_time, dur_secs."""
	site_tz_name = get_system_timezone()
	tz_name = (timezone or site_tz_name).strip()
	try:
		src_tz = ZoneInfo(tz_name)
	except (ZoneInfoNotFoundError, Exception):
		frappe.throw(_("Invalid timezone: {0}").format(tz_name), frappe.ValidationError)

	w_date = str(getdate(work_date or nowdate()))
	s_time = str(start_time or "").strip()[:8]
	if len(s_time) == 5:
		s_time += ":00"
	e_time = str(end_time or "").strip()[:8]
	if not e_time and s_time and duration_mins:
		try:
			mins = max(5, min(480, int(duration_mins)))
			e_time = (datetime.strptime(f"{w_date} {s_time}", "%Y-%m-%d %H:%M:%S") + timedelta(minutes=mins)).strftime("%H:%M:%S")
		except ValueError:
			pass
	if len(e_time) == 5:
		e_time += ":00"
	if not (s_time and e_time):
		frappe.throw(_("Start time and end time are required."), frappe.ValidationError)

	try:
		st = datetime.strptime(f"{w_date} {s_time}", "%Y-%m-%d %H:%M:%S")
		et = datetime.strptime(f"{w_date} {e_time}", "%Y-%m-%d %H:%M:%S")
	except ValueError:
		frappe.throw(_("Invalid start or end time format."), frappe.ValidationError)
	if et <= st:
		et += timedelta(days=1)
	return frappe._dict(
		tz_name=tz_name,
		src_tz=src_tz,
		site_tz=ZoneInfo(site_tz_name),
		work_date=w_date,
		start_time=s_time,
		dur_secs=int((et - st).total_seconds()),
	)


def _check_meet_work(project, task, organizer):
	"""The project and task a Meet is for, once the organiser may use them."""
	clean_project = (project or "").strip() or None
	clean_task = (task or "").strip() or None
	if clean_project:
		if not frappe.db.exists("Project", clean_project):
			frappe.throw(_("Selected project does not exist."))
		if not frappe.has_permission("Project", "read", clean_project, user=organizer):
			frappe.throw(_("Not permitted to schedule on project {0}.").format(clean_project), frappe.PermissionError)
	if clean_task:
		if not frappe.db.exists("Task", clean_task):
			frappe.throw(_("Selected task does not exist."))
		if not frappe.has_permission("Task", "read", clean_task, user=organizer):
			frappe.throw(_("Not permitted to schedule on task {0}.").format(clean_task), frappe.PermissionError)
	return clean_project, clean_task


def _meet_people(participants, organizer, project, already_in=()):
	"""The organiser and the team members invited. Those ``already_in`` were checked when invited."""
	team_users = list(dict.fromkeys([organizer, *[u for u in _parse_list(participants) if u]]))
	for u in team_users:
		if u in already_in:
			continue
		u_meta = frappe.db.get_value("User", u, ["enabled", "user_type"], as_dict=True)
		if not u_meta:
			frappe.throw(_("Participant {0} does not exist.").format(u))
		if not u_meta.get("enabled") or u_meta.get("user_type") != "System User":
			frappe.throw(_("Participant {0} is disabled or not a team user.").format(u), frappe.ValidationError)
		if is_project_client(u) or u == "Guest":
			frappe.throw(_("External client user {0} should be added as a contact, not a team block.").format(u), frappe.ValidationError)
		# A Meet goes onto the invitee's own plan: the project must be shared, or the organiser must have
		# access to that person (the same rule as a huddle invite)
		if u != organizer and not can_access_user_data(u, organizer):
			if not project:
				frappe.throw(_("Not authorized to schedule a Meet for {0}.").format(u), frappe.PermissionError)
			if not frappe.has_permission("Project", "read", project, user=u):
				frappe.throw(_("Participant {0} does not have access to project {1}.").format(u, project), frappe.PermissionError)
	return team_users


def _meet_guests(external_contacts):
	ext_rows = []
	for c in _parse_list(external_contacts):
		if isinstance(c, dict):
			cname = c.get("contact")
			dname = c.get("display_name") or cname
		else:
			cname = str(c).strip()
			dname = cname
		resolved_contact = None
		if cname and frappe.db.exists("DocType", "Contact"):
			if frappe.db.exists("Contact", cname):
				resolved_contact = cname
			elif "@" in cname:
				resolved_contact = frappe.db.get_value("Contact", {"email_id": cname}, "name")
		if resolved_contact:
			ext_rows.append({"contact": resolved_contact, "display_name": dname})
		elif dname:
			ext_rows.append({"contact": None, "display_name": dname})
	return ext_rows


def _meet_details(title, agenda, project, link_info, tz_name):
	"""What every block of one Meet says about it."""
	clean_title = (title or "").strip() or "Team Meet"
	clean_agenda = (agenda or "").strip()
	return {
		"project": project,
		"work_item_label": f"Meet: {clean_title}",
		"deliverable_notes": clean_agenda or f"Scheduled Meet: {clean_title}",
		"meet_join_url": link_info["url"],
		"meet_dial_in": link_info["dial_in"],
		"meet_url_source": link_info["source_label"],
		"meet_agenda": clean_agenda,
		"meet_timezone": tz_name,
	}


def _new_meet_block(person, slot, details, billing, series_id, recurrence, repeat_until):
	b = frappe.new_doc("Planned Work Block")
	b.update({
		**details,
		"employee": person,
		"work_date": slot[0],
		"start_time": slot[1],
		"end_time": slot[2],
		"task_nature": "Work",
		"unplanned": 0,
		"status": "Planned",
		"billing_status": billing,
		"meet_recurrence": recurrence,
		"meet_series_id": series_id,
	})
	if repeat_until:
		b.meet_recurrence_until = str(getdate(repeat_until))
	return b


def _set_meet_people(doc, blocks, replies, guests):
	"""Name everyone on one person's block. ``blocks`` is person -> block, in the order shown.
	Two people are also each other's pairing partner."""
	partner = next((u for u in blocks if u != doc.employee), None) if len(blocks) == 2 else None
	doc.pairing_partner = partner
	doc.paired_block = blocks[partner] if partner else None
	doc.set("meet_participants", [])
	for person, linked in blocks.items():
		doc.append("meet_participants", {
			"user": person,
			"display_name": frappe.db.get_value("User", person, "full_name") or person,
			"rsvp_status": replies.get(person) or "Pending",
			"linked_block": linked,
		})
	for guest in guests:
		doc.append("meet_participants", {
			"contact": guest["contact"],
			"display_name": guest["display_name"],
			"rsvp_status": guest.get("rsvp_status") or "Pending",
		})


@frappe.whitelist()
def schedule_meet(
	title="",
	work_date=None,
	start_time=None,
	end_time=None,
	duration_mins=None,
	participants=None,
	external_contacts=None,
	project=None,
	task=None,
	agenda="",
	meet_url=None,
	dial_in=None,
	timezone=None,
	recurrence="None",
	repeat_until=None,
):
	"""Creates a scheduled Meet as Planned Work Blocks (one per internal team participant)
	with external client contacts recorded in meet_participants without fabricating blocks for them."""
	organizer = _require_team_user()
	rec = (recurrence or "None").strip()
	if rec not in ALLOWED_RECURRENCE:
		frappe.throw(_("Invalid recurrence option: {0}").format(rec), frappe.ValidationError)

	when = _meet_times(work_date, start_time, end_time, duration_mins, timezone)
	clean_project, clean_task = _check_meet_work(project, task, organizer)
	team_users = _meet_people(participants, organizer, clean_project)
	guests = _meet_guests(external_contacts)

	occ_dates, cut_short = _expand_occurrence_dates(when.work_date, rec, repeat_until)
	site_slots = []
	for occ_d in occ_dates:
		slot = _to_site_slot(occ_d, when.start_time, when.dur_secs, when.src_tz, when.site_tz)
		check_plan_date(*slot)
		site_slots.append(slot)

	link_info = resolve_meet_link(
		project=clean_project,
		organizer=organizer,
		custom_url=meet_url,
		custom_dial_in=dial_in,
	)
	details = _meet_details(title, agenda, clean_project, link_info, when.tz_name)
	billing = _default_billing_status(clean_project)
	series_id = uuid.uuid4().hex[:10]

	created_blocks = []
	for slot in site_slots:
		occ_blocks = {}
		for u in team_users:
			b = _new_meet_block(u, slot, details, billing, series_id, rec, repeat_until)
			# Only link the task on the organizer's block so invitees are not auto-assigned to it
			if u == organizer:
				b.task = clean_task
			b.insert(ignore_permissions=True)
			occ_blocks[u] = b.name
			created_blocks.append(b.name)

		# Everyone is named on every block only once all of them exist
		for bname in occ_blocks.values():
			doc = frappe.get_doc("Planned Work Block", bname)
			_set_meet_people(doc, occ_blocks, {organizer: "Accepted"}, guests)
			doc.save(ignore_permissions=True)

	return {
		"series_id": series_id,
		"blocks": created_blocks,
		"link_info": link_info,
		"occurrence_count": len(occ_dates),
		"last_date": str(occ_dates[-1]),
		"cut_short": cut_short,
		"max_occurrences": MAX_OCCURRENCES,
		"max_repeat_days": MAX_REPEAT_DAYS,
	}


def _slot_times(slot):
	return slot_datetimes(dict(zip(("work_date", "start_time", "end_time"), slot)))


def _own_time(block):
	"""When a block's Meet is, on the clock of the time zone it was scheduled in: (start, end)."""
	site_tz = ZoneInfo(get_system_timezone())
	try:
		own_tz = ZoneInfo(block.get("meet_timezone") or get_system_timezone())
	except Exception:
		own_tz = site_tz
	return tuple(dt.replace(tzinfo=site_tz).astimezone(own_tz) for dt in slot_datetimes(block))


def _meet_locked_reason(blocks, now_dt):
	"""Why a Meet can no longer be changed, or None. ``blocks`` starts with the organiser's own."""
	if slot_datetimes(blocks[0].as_dict())[0] <= now_dt:
		return _("This Meet has already started, so it cannot be changed.")
	if blocks[0].status != "Planned":
		return _("This Meet is cancelled or already done, so it cannot be changed.")
	if any(b.sessions or b.meet_attendance for b in blocks):
		return _("Someone has already joined this Meet, so it cannot be changed.")
	return None


@frappe.whitelist(methods=["POST"])
@retry_on_clash
def update_meet(
	block_name,
	following=False,
	title="",
	work_date=None,
	start_time=None,
	end_time=None,
	duration_mins=None,
	participants=None,
	external_contacts=None,
	project=None,
	task=None,
	agenda="",
	meet_url=None,
	dial_in=None,
	timezone=None,
):
	"""The organiser changes a Meet for everyone, on this date or on this and all later dates.

	Everything the form shows is sent, as when scheduling. New people are invited and people left
	out lose the block. A new time asks everyone to reply again; any other change keeps replies.
	A Meet somebody joined is left alone: they have time on it."""
	user = _require_team_user()
	row = frappe.db.get_value(
		"Planned Work Block", block_name,
		["name", "owner", "employee", "meet_series_id", "work_date", "start_time"], as_dict=True,
	)
	if not row or not row.meet_series_id or user not in (row.owner, row.employee):
		frappe.throw(_("Meet not found."), frappe.PermissionError)
	if row.owner != user:
		frappe.throw(_("Only the organiser can change this Meet."), frappe.PermissionError)
	if row.employee != user:
		frappe.throw(_("Meet not found."), frappe.PermissionError)

	hosted = [block_name]
	if str(following).lower() in ("1", "true", "yes"):
		main_start = slot_datetimes(row)[0]
		later = frappe.get_all(
			"Planned Work Block",
			filters={
				"meet_series_id": row.meet_series_id, "owner": user, "employee": user,
				"work_date": [">=", row.work_date], "name": ["!=", block_name],
			},
			fields=["name", "work_date", "start_time"],
			order_by="work_date asc, start_time asc",
		)
		hosted += [r.name for r in later if slot_datetimes(r)[0] > main_start]
	linked = frappe.get_all(
		"OmniTrack Meet Participant",
		filters={"parent": ["in", hosted], "parenttype": "Planned Work Block"},
		pluck="linked_block",
	)
	# Always in the same order, so a reply arriving at the same time waits instead of deadlocking
	docs = {
		n: frappe.get_doc("Planned Work Block", n, for_update=True)
		for n in sorted({*hosted, *filter(None, linked)})
		if frappe.db.exists("Planned Work Block", n)
	}

	now_dt = now_datetime()
	main = docs[block_name]
	when = _meet_times(work_date, start_time, end_time, duration_mins, timezone)
	clean_project, clean_task = _check_meet_work(project, task, user)
	already_in = {user}
	if clean_project == (main.project or None):
		already_in.update(r.user for r in main.meet_participants if r.user)
	team_users = _meet_people(participants, user, clean_project, already_in)
	guests = _meet_guests(external_contacts)
	link_info = resolve_meet_link(
		project=clean_project, organizer=user, custom_url=meet_url, custom_dial_in=dial_in
	)
	details = _meet_details(title, agenda, clean_project, link_info, when.tz_name)
	# Read before anything changes: when this Meet moves, later dates move by as many days to the
	# same new time. Otherwise each keeps its own time, which may have been set on its own.
	old_dates = {n: _own_time(docs[n].as_dict())[0].date() for n in hosted}
	shift = getdate(when.work_date) - old_dates[block_name]
	slot_on = lambda day: _to_site_slot(day, when.start_time, when.dur_secs, when.src_tz, when.site_tz)
	moving = _slot_times(slot_on(getdate(when.work_date))) != slot_datetimes(main.as_dict())

	news, changed_dates = {}, 0
	for name in hosted:
		host = docs[name]
		people = [host, *(docs[r.linked_block] for r in host.meet_participants if r.linked_block in docs and r.linked_block != name)]
		refusal = _meet_locked_reason(people, now_dt)
		if refusal:
			if name == block_name:
				frappe.throw(refusal, frappe.ValidationError)
			continue
		slot = slot_on(old_dates[name] + shift) if moving else (str(host.work_date), str(host.start_time), str(host.end_time))
		told = _change_one_meet(host, docs, slot, details, clean_task, team_users, guests)
		changed_dates += told is not None
		for person, kind in (told or {}).items():
			news.setdefault(person, (kind, host, slot))

	for person, (kind, host, slot) in news.items():
		_tell_about_change(person, kind, host, slot, changed_dates > 1)
	return {"ok": True, "changed_dates": changed_dates, "notified": sorted(news)}


def _change_one_meet(host, docs, slot, details, task, team_users, guests):
	"""Apply a change to one date of a Meet. Returns {person: what they are told}, or None when
	nothing on this date is different."""
	organizer = host.employee
	before = {r.user: r for r in host.meet_participants if r.user}
	old_guests = {r.display_name: r for r in host.meet_participants if not r.user}
	moved = slot_datetimes(host.as_dict()) != _slot_times(slot)
	if moved:
		check_plan_date(*slot)
	shown = ("work_item_label", "meet_agenda", "project", "meet_join_url", "meet_dial_in")
	edited = any((host.get(f) or "") != (details[f] or "") for f in shown)
	retasked = (host.task or None) != task
	added = [u for u in team_users if u not in before]
	removed = [u for u in before if u not in team_users]
	guests_changed = [g["display_name"] for g in guests] != list(old_guests)
	if not (moved or edited or retasked or added or removed or guests_changed or host.meet_timezone != details["meet_timezone"]):
		return None

	billing = host.billing_status
	if (host.project or None) != details["project"]:
		billing = _default_billing_status(details["project"])
	replies = {u: "Pending" if moved else r.rsvp_status for u, r in before.items()}
	replies[organizer] = "Accepted"
	guest_rows = [
		{
			"contact": g["contact"] or getattr(old_guests.get(g["display_name"]), "contact", None),
			"display_name": g["display_name"],
			"rsvp_status": None if moved else getattr(old_guests.get(g["display_name"]), "rsvp_status", None),
		}
		for g in guests
	]

	told, blocks = {}, {}
	for person in team_users:
		doc = host if person == organizer else docs.get(person in before and before[person].linked_block)
		if not doc:
			doc = _new_meet_block(
				person, slot, details, billing, host.meet_series_id, host.meet_recurrence, host.meet_recurrence_until
			)
			doc.insert(ignore_permissions=True)
			docs[doc.name] = doc
			told[person] = "added"
		elif person != organizer and (moved or (edited and replies[person] != "Declined")):
			told[person] = "moved" if moved else "changed"
		blocks[person] = doc.name

	for person, name in blocks.items():
		doc = docs[name]
		# Moved to another day by its owner, or already worked: that block is theirs now
		if doc.status in ("Planned", "Cancelled"):
			doc.update({**details, "work_date": slot[0], "start_time": slot[1], "end_time": slot[2], "billing_status": billing})
			if moved and doc.status == "Cancelled":
				doc.status, doc.cancel_reason = "Planned", ""
			if person == organizer and retasked:
				# The block's own list of tasks would otherwise bring the old one back
				doc.work_item, doc.task = None, task
				doc.set("tasks", [])
			if moved:
				frappe.cache.delete_value(f"{REMINDER_SENT_PREFIX}{name}")
		_set_meet_people(doc, blocks, replies, guest_rows)
		doc.save(ignore_permissions=True)

	for person in removed:
		doc = docs.get(before[person].linked_block)
		if not doc:
			continue
		if doc.status != "Cancelled":
			told[person] = "removed"
		if doc.status == "Planned":
			doc.status, doc.cancel_reason = "Cancelled", "Meeting Cancelled"
		# Without a row they are out of the Meet: they no longer see who is in it, and cannot reply
		doc.set("meet_participants", [])
		doc.pairing_partner = doc.paired_block = None
		doc.save(ignore_permissions=True)
	return told


def _tell_about_change(person, kind, host, slot, more_dates):
	title = (host.work_item_label or "").replace("Meet: ", "", 1)
	start = _slot_times(slot)[0].strftime("%d %b, %H:%M")
	when = start + (" and later dates" if more_dates else "")
	heading, message = {
		"added": (f"New Meet: {title}", f"{when}. Please reply."),
		"removed": (f"You are no longer in the Meet: {title}", when),
		"moved": (f"Meet moved: {title}", f"Now {when}. Please reply again."),
		"changed": (f"Meet changed: {title}", when),
	}[kind]
	dispatch_block_notification(
		user=person,
		title=heading,
		message=message,
		action_url="/omnitrack",
		alert_type="meet_changed",
		block_name=host.name if kind == "removed" else next((r.linked_block for r in host.meet_participants if r.user == person), None),
	)


@frappe.whitelist()
@retry_on_clash
def rsvp_meet(block_name, status="Accepted", cancel_reason=None):
	user = _require_team_user()
	if status not in ALLOWED_RSVP:
		frappe.throw(_("Invalid RSVP status: {0}").format(status), frappe.ValidationError)
	if not frappe.db.exists("Planned Work Block", block_name):
		frappe.throw(_("Meet block not found."))

	doc = frappe.get_doc("Planned Work Block", block_name)
	participant_users = {r.user for r in (doc.meet_participants or []) if r.user}
	if user != doc.employee and user not in participant_users:
		frappe.throw(_("Not authorized to RSVP for this Meet."), frappe.PermissionError)
	if status == "Declined" and doc.owner == user:
		frappe.throw(_("The Meet organiser cannot decline their own Meet."), frappe.ValidationError)

	own = [n for n in {doc.name, *(r.linked_block for r in doc.meet_participants or [] if r.user == user)} if n]
	if status == "Declined" and any(
		b.sessions or b.meet_attendance in IN_PROGRESS
		for b in (frappe.get_doc("Planned Work Block", n) for n in own if frappe.db.exists("Planned Work Block", n))
		if b.employee == user
	):
		# Declining cancels the block, and the time on it would no longer count
		frappe.throw(_("You already joined this Meet, so it cannot be declined."), frappe.ValidationError)

	raw_reason = (cancel_reason or "").strip()
	safe_reason = raw_reason if raw_reason in ALLOWED_CANCEL_REASONS else "Meeting Cancelled"

	linked_names = {doc.name}
	for r in doc.meet_participants or []:
		if r.linked_block:
			linked_names.add(r.linked_block)

	# Always in the same order, so two people replying at once wait instead of deadlocking
	docs = [
		frappe.get_doc("Planned Work Block", bname, for_update=True)
		for bname in sorted(linked_names)
		if frappe.db.exists("Planned Work Block", bname)
	]
	# The page may have been open since before the organiser changed or called off the Meet
	if not any(row.user == user for b in docs for row in b.meet_participants or []):
		frappe.throw(_("You are no longer in this Meet."), frappe.ValidationError)
	if status != "Declined" and any(b.employee == b.owner and b.status == "Cancelled" for b in docs):
		frappe.throw(_("The organiser cancelled this Meet."), frappe.ValidationError)
	for b in docs:
		changed = False
		for row in b.meet_participants or []:
			if row.user == user:
				row.rsvp_status = status
				changed = True
		if status == "Declined" and b.employee == user:
			b.status = "Cancelled"
			b.cancel_reason = safe_reason
			changed = True
		elif status in ("Accepted", "Tentative") and b.employee == user and b.status == "Cancelled":
			b.status = "Planned"
			b.cancel_reason = ""
			changed = True
		if changed:
			b.save(ignore_permissions=True)

	return {"ok": True, "block_name": block_name, "rsvp_status": status}


@frappe.whitelist(methods=["POST"])
@retry_on_clash
def cancel_meet(block_name, following=False):
	"""The organiser calls off a Meet for everyone, on this date or on this and all later dates.
	A Meet that has started is left alone: people may have time on it."""
	user = _require_team_user()
	row = frappe.db.get_value(
		"Planned Work Block", block_name, ["owner", "employee", "meet_series_id", "work_date", "start_time"], as_dict=True
	)
	if not row or not row.meet_series_id or user not in (row.owner, row.employee):
		frappe.throw(_("Meet not found."), frappe.PermissionError)
	if row.owner != user:
		frappe.throw(_("Only the organiser can cancel this Meet. You can decline it instead."), frappe.PermissionError)
	now_dt = now_datetime()
	if slot_datetimes(row)[0] <= now_dt:
		frappe.throw(_("This Meet has already started, so it cannot be cancelled."), frappe.ValidationError)

	names = {block_name}
	if str(following).lower() in ("1", "true", "yes"):
		names.update(frappe.get_all(
			"Planned Work Block",
			filters={"meet_series_id": row.meet_series_id, "owner": user, "work_date": [">=", row.work_date]},
			pluck="name",
		))
	names.update(filter(None, frappe.get_all(
		"OmniTrack Meet Participant",
		filters={"parent": ["in", list(names)], "parenttype": "Planned Work Block"},
		pluck="linked_block",
	)))

	first_by_user, dates = {}, set()
	for name in sorted(names):
		if not frappe.db.exists("Planned Work Block", name):
			continue
		b = frappe.get_doc("Planned Work Block", name, for_update=True)
		if b.meet_series_id != row.meet_series_id or b.status == "Cancelled" or b.sessions or b.meet_attendance:
			continue
		start_dt = slot_datetimes(b.as_dict())[0]
		if start_dt <= now_dt:
			continue
		b.status = "Cancelled"
		b.cancel_reason = "Meeting Cancelled"
		b.save(ignore_permissions=True)
		dates.add(b.work_date)
		if b.employee != user and (b.employee not in first_by_user or start_dt < first_by_user[b.employee][0]):
			first_by_user[b.employee] = (start_dt, b)

	for person, (start_dt, b) in first_by_user.items():
		dispatch_block_notification(
			user=person,
			title=f"Meet cancelled: {(b.work_item_label or '').replace('Meet: ', '', 1)}",
			message=f"{start_dt.strftime('%d %b, %H:%M')}" + (" and later dates" if len(dates) > 1 else ""),
			action_url="/omnitrack",
			alert_type="meet_cancelled",
			block_name=b.name,
		)
	return {"ok": True, "cancelled_dates": len(dates), "notified": sorted(first_by_user)}


@frappe.whitelist()
def cross_file_meet_session(block_name, from_time, to_time, notes, target_users=None):
	"""One write-up, multiple timesheets: copies the Meet write-up & session onto
	other participants' linked blocks at approval_status='Pending Approval'.

	Only the minutes a teammate has not recorded yet are added; someone whose time is all
	recorded already is left alone and named in `already_recorded`."""
	caller = _require_team_user()
	if not frappe.db.exists("Planned Work Block", block_name):
		frappe.throw(_("Meet block not found."))

	source_block = frappe.get_doc("Planned Work Block", block_name)
	if source_block.employee != caller and not can_access_user_data(source_block.employee, caller):
		frappe.throw(_("Not authorized to cross-file from this Meet."), frappe.PermissionError)

	clean_notes = (notes or "").strip()
	if len(clean_notes) < 3:
		frappe.throw(_("Please enter a Meet write-up before sharing."), frappe.ValidationError)

	f_time = str(from_time or "").strip()[:8]
	t_time = str(to_time or "").strip()[:8]
	if len(f_time) == 5:
		f_time += ":00"
	if len(t_time) == 5:
		t_time += ":00"
	try:
		st = datetime.strptime(f"{source_block.work_date} {f_time}", "%Y-%m-%d %H:%M:%S")
		et = datetime.strptime(f"{source_block.work_date} {t_time}", "%Y-%m-%d %H:%M:%S")
	except ValueError:
		frappe.throw(_("Invalid session time format."), frappe.ValidationError)
	if et <= st:
		et += timedelta(days=1)
	hours = max(0.02, round((et - st).total_seconds() / 3600.0, 2))

	requested = set(_parse_list(target_users))
	filed, already = [], []
	for row in sorted(source_block.meet_participants or [], key=lambda r: r.user or ""):
		if not row.user or row.user == caller or not row.linked_block:
			continue
		if requested and row.user not in requested:
			continue
		if not can_access_user_data(row.user, caller):
			frappe.throw(_("Not authorized to file time for {0}.").format(row.user), frappe.PermissionError)

		_lock_person(row.user)
		t_block = frappe.get_doc("Planned Work Block", row.linked_block, for_update=True)
		if t_block.status == "Cancelled":
			frappe.throw(_("Cannot cross-file onto Declined/Cancelled block {0}.").format(t_block.name), frappe.ValidationError)
		if t_block.approval_status == "Approved":
			frappe.throw(_("Cannot cross-file onto already Approved block {0}.").format(t_block.name), frappe.ValidationError)
		check_timesheet_date_permission(t_block.work_date, user=caller)

		start = datetime.combine(getdate(t_block.work_date), st.time())
		end = start + (et - st)
		# A running stopwatch will record everything after its own start
		timer = _timer_start(row.user)
		pieces = free_pieces(row.user, start, min(end, timer) if timer else end)
		if not pieces:
			already.append(row.display_name or row.user)
			continue

		if not (t_block.deliverable_notes or "").strip() or (t_block.deliverable_notes or "").startswith("Scheduled Meet:"):
			t_block.deliverable_notes = clean_notes
			# The write-up replaces a placeholder, not a plan; which days may be logged is checked above
			t_block.flags.ignore_past_block_lock = True
		t_block.approval_status = "Pending Approval"
		t_block.approved_by = None
		for piece_start, piece_end in pieces:
			add_piece(t_block, piece_start, piece_end, notes=clean_notes, task_nature="Work")
		t_block.save(ignore_permissions=True)
		filed.append(t_block)

	if already and not filed:
		frappe.throw(
			_("Nothing to add: {0} already recorded this time, or their stopwatch is running.").format(", ".join(already)),
			frappe.ValidationError,
		)
	for t_block in filed:
		refresh_after_logging(t_block)

	return {"ok": True, "updated_blocks": [b.name for b in filed], "already_recorded": already, "hours": hours}


def get_meets_for_user(user):
	"""The user's running and coming Meets, and those that ended since yesterday.

	Time can be cross-filed only once a Meet is over, so the ended ones stay available."""
	if not user or user == "Guest" or is_project_client(user):
		return {"upcoming_meets": [], "ended_meets": []}
	now_dt = now_datetime()
	# From yesterday: a Meet that began before midnight may still be running
	since = (now_dt - timedelta(days=1)).strftime("%Y-%m-%d")
	rows = frappe.get_all(
		"Planned Work Block",
		filters={
			"employee": user,
			"work_date": [">=", since],
			"status": ["!=", "Cancelled"],
			"meet_series_id": ["is", "set"],
		},
		fields=[
			"name",
			"owner",
			"status",
			"work_date",
			"start_time",
			"end_time",
			"work_item_label",
			"project",
			"task",
			"meet_join_url",
			"meet_dial_in",
			"meet_url_source",
			"meet_agenda",
			"meet_timezone",
			"billing_status",
			"approval_status",
			"meet_series_id",
			"meet_attendance",
			"meet_joined_at",
			"actual_hours",
		],
		order_by="work_date asc, start_time asc",
	)
	# Limited only after the ended ones are gone, or a busy morning would hide the afternoon's Meets
	upcoming, ended = [], []
	for r in rows:
		if slot_datetimes(r)[1] <= now_dt:
			ended.append(r)
		elif r["status"] in ("Planned", "In Progress", "Missed") or r["meet_attendance"]:
			upcoming.append(r)
	upcoming = upcoming[:UPCOMING_LIMIT]
	ended = ended[::-1][:UPCOMING_LIMIT]
	rows = upcoming + ended
	if not rows:
		return {"upcoming_meets": [], "ended_meets": []}

	# The last date of each series this person still has, for "this and later ones"
	last_dates = dict(frappe.get_all(
		"Planned Work Block",
		filters={"employee": user, "meet_series_id": ["in", list({r["meet_series_id"] for r in rows})], "status": ["!=", "Cancelled"]},
		fields=["meet_series_id", {"MAX": "work_date", "as": "last_date"}],
		group_by="meet_series_id",
		as_list=True,
	))
	block_names = [r["name"] for r in rows]
	all_parts = frappe.get_all(
		"OmniTrack Meet Participant",
		filters={"parent": ["in", block_names], "parenttype": "Planned Work Block"},
		fields=["parent", "user", "contact", "display_name", "rsvp_status"],
		order_by="idx asc",
	)
	parts_by_parent = {}
	for p in all_parts:
		parts_by_parent.setdefault(p["parent"], []).append(p)

	out = []
	for r in rows:
		start_dt, end_dt = slot_datetimes(r)
		own_start, own_end = _own_time(r)

		my_rsvp = "Accepted"
		participants = []
		for p in parts_by_parent.get(r["name"], []):
			if p.get("user") == user:
				my_rsvp = p.get("rsvp_status") or "Pending"
			participants.append({
				"user": p.get("user"),
				"contact": p.get("contact"),
				"display_name": p.get("display_name") or p.get("user") or p.get("contact"),
				"rsvp_status": p.get("rsvp_status") or "Pending",
			})
		safe_url = _safe_display_url(r.get("meet_join_url"))
		out.append({
			"name": r["name"],
			"title": (r["work_item_label"] or "").replace("Meet: ", "", 1),
			"work_date": str(r["work_date"]),
			"start_time": start_dt.strftime("%H:%M"),
			"end_time": end_dt.strftime("%H:%M"),
			"project": r["project"] or "",
			"task": r["task"] or "",
			"meet_join_url": safe_url,
			"meet_dial_in": r["meet_dial_in"] or "",
			"meet_url_source": r["meet_url_source"] or "",
			"provider": detect_meet_provider(safe_url),
			"meet_agenda": r["meet_agenda"] or "",
			"meet_timezone": r["meet_timezone"] or get_system_timezone(),
			# The same time on the clock of the Meet's own time zone, which is what gets edited
			"own_date": own_start.strftime("%Y-%m-%d"),
			"own_start_time": own_start.strftime("%H:%M"),
			"own_end_time": own_end.strftime("%H:%M"),
			"billing_status": r["billing_status"] or "Non-Billable",
			"my_rsvp": my_rsvp,
			"is_organizer": r.get("owner") == user,
			"has_later_dates": last_dates.get(r["meet_series_id"], r["work_date"]) > r["work_date"],
			"has_started": start_dt <= now_dt,
			"has_ended": end_dt <= now_dt,
			"attendance": r["meet_attendance"] or "",
			"joined_at": get_datetime(r["meet_joined_at"]).strftime("%H:%M") if r["meet_joined_at"] else "",
			"recorded_hours": flt(r["actual_hours"], 2),
			"waiting_for_timer": r["meet_attendance"] in IN_PROGRESS and waits_for_timer(user, end_dt),
			"participants": participants,
		})
	return {"upcoming_meets": out[: len(upcoming)], "ended_meets": out[len(upcoming) :]}


def send_upcoming_meet_reminders(test_now=None):
	"""Reuses OmniTrack Push Subscription via dispatch_block_notification."""
	cfg = get_meet_settings()
	lead_mins = cfg["reminder_lead_mins"]
	now_dt = test_now or now_datetime()
	# Just before midnight the Meets about to start are on tomorrow's date
	days = sorted({now_dt.strftime("%Y-%m-%d"), (now_dt + timedelta(minutes=lead_mins)).strftime("%Y-%m-%d")})

	blocks = frappe.get_all(
		"Planned Work Block",
		filters={
			"work_date": ["in", days],
			"status": "Planned",
			"meet_series_id": ["is", "set"],
		},
		fields=["name", "employee", "work_date", "start_time", "work_item_label", "meet_join_url"],
		order_by="work_date asc, start_time asc",
	)
	sent = 0
	for b in blocks:
		if not b.get("employee") or not b.get("start_time"):
			continue
		st_str = str(b["start_time"]).strip().zfill(8)[:8]
		try:
			start_dt = datetime.strptime(f"{b['work_date']} {st_str}", "%Y-%m-%d %H:%M:%S")
		except ValueError:
			continue
		mins_left = (start_dt - now_dt).total_seconds() / 60.0
		if 0 <= mins_left <= lead_mins:
			rkey = f"{REMINDER_SENT_PREFIX}{b['name']}"
			if not _claim_reminder_slot(rkey):
				continue
			title = f"Meet starting soon: {(b['work_item_label'] or '').replace('Meet: ', '', 1)}"
			safe_url = _safe_display_url(b.get("meet_join_url"))
			msg = f"Starts at {st_str[:5]}" + (f" · {safe_url}" if safe_url else "")
			dispatch_block_notification(
				user=b["employee"],
				title=title,
				message=msg,
				action_url="/omnitrack",
				alert_type="meet_reminder",
				block_name=b["name"],
			)
			sent += 1
	return sent
