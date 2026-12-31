# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

"""OmniTrack in Frappe Flow, the agent framework inside Frappe.

`hooks.py` lists the four tools under `flow_tools` and `agents` under `flow_agents`; Frappe writes
them to the site after every migrate and app install. Nothing else imports this module, so on a
Frappe without Flow it is never loaded.

The tools are thin wrappers over the dispatchers in `agent_actions.py`. Every rule the page keeps
(the log window, the payroll lock, nothing assumed, a session saved as the page saves it) lives in
those functions, so it holds here with no second copy.

- `lookup` only reads, and runs without asking.
- `session`, `schedule` and `tasks` change data: Flow shows the person what will be saved (notes
  in full) and waits for Approve.

A refusal is a plain `frappe.throw`: Flow rolls the call back and gives the model its text.
"""

from __future__ import annotations

from typing import Any

import frappe
from frappe import _
from frappe.flow import Agent, Tool, ToolContext

from omnitrack import agent_actions

# Read actions: the lookup tool runs these, and only these, without asking
LOOKUP_ACTIONS = {
	"get_workspace": ("workspace", "get_workspace"),
	"get_tasks": ("workspace", "get_tasks"),
	"status": ("session", "status"),
	"get_block": ("schedule", "get_block"),
	"analytics": ("workspace", "analytics"),
	"eod_reconcile": ("workspace", "eod_reconcile"),
}
LOOKUP_ARGS = {
	"get_workspace": ("employee", "work_date"),
	"get_tasks": ("employee", "status"),
	"status": ("employee",),
	"get_block": ("block_name", "employee"),
	"analytics": ("employee", "from_date", "to_date"),
	"eod_reconcile": ("employee", "work_date"),
}

# Write actions, per tool. Each one asks the person first.
SESSION_WRITES = ("start", "stop", "discard", "add_note", "switch", "log", "adjust", "delete")
SCHEDULE_WRITES = ("plan", "reschedule", "extend", "approve", "update", "cancel")
TASK_WRITES = ("quick_create_task", "task_workflow", "attach_tasks", "complete_task")

# The dispatcher in agent_actions each tool routes to, looked up when called
DISPATCHERS = {
	"session": "omnitrack_session",
	"schedule": "omnitrack_schedule",
	"workspace": "omnitrack_workspace",
}


# ------------------------------------------------------------------------------
# Running a tool
# ------------------------------------------------------------------------------

def _refuse_action(tool_name, action, allowed):
	hint = ""
	if action in LOOKUP_ACTIONS and tool_name != "lookup":
		hint = " " + _("'{0}' only reads: use the lookup tool.").format(action)
	frappe.throw(
		_("{0} cannot do '{1}'. Choose one of: {2}.").format(tool_name, action, ", ".join(allowed)) + hint
	)


def _clean(args):
	"""Drop the empty values a model sends for parameters it does not mean to set."""
	return {k: v for k, v in args.items() if v is not None and v != ""}


def _run(which, action, args):
	return getattr(agent_actions, DISPATCHERS[which])(action=action, **args)


def _write(tool_name, which, allowed, action, args):
	act = str(action or "").strip().lower()
	if act not in allowed:
		_refuse_action(tool_name, act, allowed)
	return _run(which, act, _clean(args))


def run_lookup(action: str, *, ctx: ToolContext, **kwargs: Any) -> Any:
	act = str(action or "").strip().lower()
	if act not in LOOKUP_ACTIONS:
		_refuse_action("lookup", act, list(LOOKUP_ACTIONS))
	allowed = LOOKUP_ARGS[act]
	args = _clean(kwargs)
	extra = sorted(k for k in args if k not in allowed)
	if extra:
		frappe.throw(_("lookup '{0}' takes only {1}, not {2}.").format(act, ", ".join(allowed), ", ".join(extra)))
	which, target = LOOKUP_ACTIONS[act]
	return _run(which, target, args)


def run_session(action: str, *, ctx: ToolContext, **kwargs: Any) -> Any:
	return _write("session", "session", SESSION_WRITES, action, kwargs)


def run_schedule(action: str, *, ctx: ToolContext, **kwargs: Any) -> Any:
	return _write("schedule", "schedule", SCHEDULE_WRITES, action, kwargs)


def run_tasks(action: str, *, ctx: ToolContext, **kwargs: Any) -> Any:
	return _write("tasks", "workspace", TASK_WRITES, action, kwargs)


# ------------------------------------------------------------------------------
# What the person is asked before a write
# ------------------------------------------------------------------------------

def _what(action, args):
	n = len(args.get("blocks") or [])
	return {
		"start": _("Start a work session"),
		"stop": _("Stop the running session and save it"),
		"discard": _("Throw away the running session. Nothing of it is saved."),
		"add_note": _("Add a log line to the running session"),
		"switch": _("Save the running session and start the next work"),
		"log": _("Log finished work"),
		"adjust": _("Change a logged session"),
		"delete": _("Delete a logged session. This cannot be undone."),
		"plan": _("Plan {0} work block(s)").format(n),
		"reschedule": _("Move a work block"),
		"extend": (
			_("Extend block {0} by {1} minutes").format(args["block_name"], args.get("extend_minutes") or 30)
			if args.get("block_name")
			else _("Extend the block being timed by {0} minutes").format(args.get("extend_minutes") or 30)
		),
		"approve": _("Approve work blocks"),
		"update": _("Change a work block"),
		"cancel": _("Cancel a work block"),
		"quick_create_task": _("Create a task"),
		"task_workflow": _("Apply '{0}' to {1} {2}").format(
			args.get("workflow_action") or "?", args.get("doctype") or "Task", args.get("docname") or "?"
		),
		"attach_tasks": _("Add tasks to a work block"),
		"complete_task": _("Mark a checklist item done") if args.get("completed", True) else _("Mark a checklist item not done"),
	}.get(action, action)


def _value(v):
	if isinstance(v, bool):
		return _("Yes") if v else _("No")
	if isinstance(v, list):
		return "; ".join(_value(x) for x in v)
	if isinstance(v, dict):
		return ", ".join(f"{k}: {_value(x)}" for k, x in v.items() if x not in (None, ""))
	return str(v)


def confirm_prompt(args: dict) -> str:
	"""Plain words for the Approve / Deny question: what will happen, then every value sent,
	notes in full, so the person sees the exact words saved in their name."""
	args = _clean(args or {})
	action = str(args.pop("action", "")).strip().lower()
	lines = [_what(action, args)]
	for key, val in args.items():
		label = _(key.replace("_", " ").capitalize())
		lines.append(f"{label}: {_value(val)}")
	return "\n".join(lines)


# ------------------------------------------------------------------------------
# The tools
# ------------------------------------------------------------------------------

LOOKUP_PROPERTIES = {
	"employee": {"type": "string", "description": "Target employee email."},
	"work_date": {"type": "string", "description": "Target date (YYYY-MM-DD)."},
	"from_date": {"type": "string", "description": "Analytics start date (YYYY-MM-DD)."},
	"to_date": {"type": "string", "description": "Analytics end date (YYYY-MM-DD)."},
	"status": {"type": "string", "description": "For 'get_tasks': only tasks in this status."},
	"block_name": {"type": "string", "description": "For 'get_block': the Planned Work Block ID (e.g. PWB-2026-12440)."},
}

SESSION_PROPERTIES = {
	"notes": {
		"type": "string",
		"description": (
			"Audit-ready accomplishment notes (required for 'stop', 'add_note', 'log'). "
			"Format professionally for any industry: include workstream/client context, concise bulleted deliverables "
			"or milestones accomplished, and outcomes (minimum 15 words by default; configured in OmniTrack Settings)."
		)
	},
	"block_name": {"type": "string", "description": "Target Planned Work Block ID (e.g. PWB-2026-12440)."},
	"project": {"type": "string", "description": "ERPNext Project ID."},
	"task": {"type": "string", "description": "ERPNext Task ID."},
	"hours": {"type": "number", "description": "Duration in decimal hours (e.g. 1.25, 2.5, 4.0; for manual log or adjustment)."},
	"from_time": {"type": "string", "description": "Start time (HH:MM:SS)."},
	"to_time": {"type": "string", "description": "End time (HH:MM:SS)."},
	"session_date": {"type": "string", "description": "Date of work (YYYY-MM-DD) for 'log'; for 'adjust' only to move it to another day."},
	"session_name": {"type": "string", "description": "Child session row ID (for 'adjust' or 'delete')."},
	"start_time": {"type": "string", "description": "For 'start': when it began (HH:MM:SS), if earlier than now."},
	"target_block": {"type": "string", "description": "For 'switch': the next block, one planned for today."},
	"nature": {"type": "string", "description": "The activity: 'Work', 'Break' or 'Away' (default 'Work')."},
	"employee": {"type": "string", "description": "Target employee email (defaults to current user)."},
}

SCHEDULE_PROPERTIES = {
	"blocks": {"type": "array", "description": "List of block objects with start_time, end_time, project, task, deliverable_notes."},
	"block_name": {"type": "string", "description": "The block to reschedule, extend, update, approve or cancel. For 'extend', leave it out only for the block being timed."},
	"new_date": {"type": "string", "description": "Target date for reschedule (YYYY-MM-DD)."},
	"new_start_time": {"type": "string", "description": "New start time (HH:MM:SS)."},
	"new_end_time": {"type": "string", "description": "New end time (HH:MM:SS)."},
	"extend_minutes": {"type": "integer", "description": "Minutes to extend (default 30)."},
	"work_date": {"type": "string", "description": "Work date (YYYY-MM-DD)."},
	"block_names": {"type": "array", "items": {"type": "string"}, "description": "List of block IDs for approval."},
	"comments": {"type": "string", "description": "Manager review comments ('approve'), or the new deliverable notes ('update')."},
	"cancel_reason": {"type": "string", "enum": agent_actions.CANCEL_REASONS, "description": "For 'cancel': why, the person's pick."},
	"cancel_note": {"type": "string", "description": "For 'cancel': optional, the person's own words."},
	"employee": {"type": "string", "description": "Target employee email."},
}

TASK_PROPERTIES = {
	"subject": {"type": "string", "description": "Task title/summary (for quick_create_task)."},
	"project": {"type": "string", "description": "Project ID."},
	"priority": {"type": "string", "description": "Priority ('Low', 'Medium', 'High', 'Urgent')."},
	"expected_time": {"type": "number", "description": "Estimated hours."},
	"description": {"type": "string", "description": "Task description."},
	"book_block": {"type": "boolean", "description": "True to book a block for the task too; needs block_start and block_end (or expected_time)."},
	"block_start": {"type": "string", "description": "Start of the booked block (HH:MM:SS), as the person says; nothing is assumed."},
	"block_end": {"type": "string", "description": "End of the booked block (HH:MM:SS); else expected_time sets its length."},
	"doctype": {"type": "string", "description": "DocType ('Task' or 'ToDo')."},
	"docname": {"type": "string", "description": "Document ID for workflow transition."},
	"workflow_action": {"type": "string", "description": "State transition to apply (e.g. 'Start Work', 'Close Task')."},
	"block_name": {"type": "string", "description": "Planned Work Block ID for checklist attachment."},
	"task_refs": {"type": "array", "items": {"type": "string"}, "description": "List of task references to attach."},
	"new_task_subjects": {"type": "array", "items": {"type": "string"}, "description": "Checklist items to create."},
	"task_ref": {"type": "string", "description": "Checklist item reference to complete."},
	"completed": {"type": "boolean", "description": "True for completed, False for pending."},
	"work_date": {"type": "string", "description": "Target date (YYYY-MM-DD)."},
	"employee": {"type": "string", "description": "Target employee email."},
}

LOOKUP_DESCRIPTION = (
	"Reads OmniTrack, changing nothing. "
	"Actions: 'get_workspace' (today's schedule, the running session, the summary, and log_rules: the log window, "
	"payroll_closed_through and the note minimums; read them before logging or adjusting), "
	"'get_tasks' (assigned Tasks and ToDos), 'status' (the running session), 'get_block' (one block with its sessions), "
	"'analytics' (Plan Adherence Index and plan vs actual hours), 'eod_reconcile' (the day against an 8-hour day, "
	"and blocks with no notes). A person sees only their own data unless they are an OmniTrack manager."
)
WRITE_NOTE = (
	" The person is shown what you send and approves it before it runs; "
	"reads ('status', 'get_block', 'get_workspace') are on the lookup tool."
)
TASKS_DESCRIPTION = (
	"Changes Tasks and a block's checklist. "
	"Actions: 'quick_create_task' (creates a Task or ToDo and assigns it; with book_block, also books a block, "
	"which needs block_start and block_end or expected_time: nothing is assumed), "
	"'task_workflow' (applies a status change such as 'Start Work' or 'Close Task'), "
	"'attach_tasks' (adds task references or new checklist items to a block), "
	"'complete_task' (marks a checklist item done, or not done with completed=false)."
)
SESSION_DESCRIPTION = (
	"Unified tracker for live stopwatch sessions and logged Work Sessions. "
	"Actions: 'start' (starts a session; refused while one runs, or on a block planned for another day: move the block first, or start without it), 'stop' (saves the running session: title, log lines, then notes as the last line), "
	"'discard' (throws it away unsaved: ask the person first), "
	"'add_note' (adds a log line), 'switch' (saves the running session and starts target_block, one planned for today, or task), "
	"'log' (records finished work: hours or from_time/to_time; nothing is assumed), 'adjust' (a logged session's time or notes; it keeps its day unless session_date moves it), "
	"'delete' (a logged session, per OmniTrack Settings > allow_session_deletion: ask the person first, naming the entry). "
	"Dates: an employee's last log_days_back days (default 15, today is day 1), a manager any day, nobody on or before payroll_closed_through. "
	"Notes are the person's own words: at least 15 words per session and 10 characters per log line by default (log_rules). Never invent them; a refusal saves nothing (a refused stop or switch leaves the session running), say why to the person."
) + WRITE_NOTE
SCHEDULE_DESCRIPTION = (
	"Manages Planned Work Blocks and commitments. "
	"Actions: 'plan' (batch schedules work blocks for a day), 'reschedule' (moves an unworked block to a new date/time; the original stays, marked Rescheduled), "
	"'extend' (moves a block's planned end later by extend_minutes: block_name, or the block being timed), 'approve' (manager approval for employee blocks), "
	"'update' (a block's date, times or deliverable notes), "
	"'cancel' (cancels a block for the person's cancel_reason: ask them first, naming the block, and never pick the reason; "
	"refused for a past block, one already cancelled, or one a session is recording on). "
	"A plan is for time still to come: refused for an earlier day, a day on or before Payroll Closed Through, or a slot today that has already ended. "
	"Time already worked is logged with the session tool, not planned."
) + WRITE_NOTE


def _schema(actions, properties, action_description):
	return {
		"type": "object",
		"required": ["action"],
		"properties": {
			"action": {"type": "string", "enum": list(actions), "description": action_description},
			**properties,
		},
		"additionalProperties": False,
	}


# Flow names each row omnitrack/<name>; the model calls it omnitrack__<name>
lookup = Tool(
	name="lookup",
	description=LOOKUP_DESCRIPTION,
	parameters=_schema(LOOKUP_ACTIONS, LOOKUP_PROPERTIES, "What to read."),
	func=run_lookup,
)
session = Tool(
	name="session",
	description=SESSION_DESCRIPTION,
	parameters=_schema(SESSION_WRITES, SESSION_PROPERTIES, "Session or stopwatch operation to execute."),
	func=run_session,
	requires_confirmation=True,
	confirm_prompt=confirm_prompt,
)
schedule = Tool(
	name="schedule",
	description=SCHEDULE_DESCRIPTION,
	parameters=_schema(SCHEDULE_WRITES, SCHEDULE_PROPERTIES, "Scheduling operation to execute."),
	func=run_schedule,
	requires_confirmation=True,
	confirm_prompt=confirm_prompt,
)
tasks = Tool(
	name="tasks",
	description=TASKS_DESCRIPTION + WRITE_NOTE,
	parameters=_schema(TASK_WRITES, TASK_PROPERTIES, "Task or checklist operation to execute."),
	func=run_tasks,
	requires_confirmation=True,
	confirm_prompt=confirm_prompt,
)


# ------------------------------------------------------------------------------
# The agent
# ------------------------------------------------------------------------------

AGENT_INSTRUCTIONS = """You help people track their work in OmniTrack: planned work blocks, live work sessions, logged time and tasks.

Before you log, adjust or plan anything, call the lookup tool with action 'get_workspace' and read log_rules: how many days back a person may log, the payroll lock (nothing on or before payroll_closed_through) and the note minimums.

Notes are the person's own words. Never write, pad or improve them. If the notes are too short, say how many words are missing and ask for more.

Assume nothing. Do not pick a start time, a length, the next task or a cancel reason. Ask.

Discarding a session, deleting a logged session and cancelling a block lose work. Say exactly which one before you call the tool.

When a tool refuses, nothing was saved. Tell the person the reason in plain words; do not retry with made-up values.

A person sees and changes only their own work unless they are an OmniTrack manager."""


def agents():
	"""The OmniTrack agent, for the `flow_agents` hook. An agent needs a model, so there is none
	until the site has an enabled one; the next migrate then adds it."""
	model = frappe.db.get_value("Flow Model", {"enabled": 1}, "name")
	if not model:
		return []
	return [
		Agent(
			name="assistant",
			model=model,
			description="Plans work blocks, runs and logs work sessions, and moves tasks in OmniTrack.",
			instructions=AGENT_INSTRUCTIONS,
			tools=[lookup, session, schedule, tasks],
			max_iterations=12,
		)
	]
