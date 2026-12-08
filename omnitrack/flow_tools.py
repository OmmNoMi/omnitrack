# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

"""OmniTrack's tools for Frappe Flow, the agent Frappe ships.

Flow is optional. Without it this module still imports and every sync is a no-op.

The tools are thin wrappers over the same dispatchers the FAC (MCP) tools use
(`fac.omnitrack_session`, `fac.omnitrack_schedule`, `fac.omnitrack_workspace`). Every rule the
page keeps (the log window, the payroll lock, nothing assumed, a session saved as the page saves
it) lives in those functions, so it holds here with no second copy. Schemas and descriptions
come from the FAC tool classes for the same reason.

Flow asks the person before a tool runs only when the whole tool is marked
`requires_confirmation`, so reads and writes are split:

- `omnitrack_lookup` only reads, and runs without asking.
- `omnitrack_session`, `omnitrack_schedule` and `omnitrack_tasks` change data, and Flow shows
  the person what will be saved (notes in full) and waits for Approve.

Flow catches a tool's exception and hands its text to the model, and the request then goes on
and commits. A refused write is therefore rolled back to a savepoint here, so a refusal changes
nothing, as it does on the page.
"""

from __future__ import annotations

import copy
from typing import Any

import frappe
from frappe import _

from omnitrack import fac

try:
	from flow import Tool
except Exception:  # Flow is not installed
	Tool = None

AGENT_TITLE = "OmniTrack"
AGENT_MAX_ITERATIONS = 12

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

# The FAC dispatchers each tool routes to, looked up when called
DISPATCHERS = {
	"session": "omnitrack_session",
	"schedule": "omnitrack_schedule",
	"workspace": "omnitrack_workspace",
}


def _dispatcher(which):
	return getattr(fac, DISPATCHERS[which])


# ------------------------------------------------------------------------------
# Running a tool
# ------------------------------------------------------------------------------

def _refuse_action(tool_name, action, allowed):
	hint = ""
	if action in LOOKUP_ACTIONS and tool_name != "omnitrack_lookup":
		hint = " " + _("'{0}' only reads: use omnitrack_lookup.").format(action)
	frappe.throw(
		_("{0} cannot do '{1}'. Choose one of: {2}.").format(tool_name, action, ", ".join(allowed)) + hint
	)


def _quiet(fn, *a, **kw):
	"""Run a tool; if it is refused, drop the pop-up message the refusal queued.

	Flow hands the exception's text to the model and the request then ends normally, so a
	frappe.throw message left in message_log would also open a dialog behind the chat.
	"""
	message_count = len(frappe.local.message_log or [])
	try:
		return fn(*a, **kw)
	except Exception:
		if frappe.local.message_log:
			del frappe.local.message_log[message_count:]
		raise


def _run_write(dispatcher, action, args):
	"""Run a write; if it is refused, undo whatever it wrote.

	Flow turns the exception into text for the model and the request still commits, so without
	the savepoint a refusal halfway through would keep its first writes. A commit or a full
	rollback inside the write ends the transaction and the savepoint with it, so it is rolled
	back to (or released) only when neither ran.
	"""
	save_point = "omnitrack_flow_" + frappe.generate_hash(length=10)
	ended = []
	frappe.db.savepoint(save_point)
	frappe.db.before_commit.add(lambda: ended.append("commit"))
	frappe.db.before_rollback.add(lambda: ended.append("rollback"))
	try:
		result = dispatcher(action=action, **args)
	except Exception:
		if not ended:
			frappe.db.rollback(save_point=save_point)
		raise
	if not ended:
		frappe.db.release_savepoint(save_point)
	return result


def _clean(args):
	"""Drop the empty values a model sends for parameters it does not mean to set."""
	return {k: v for k, v in args.items() if v is not None and v != ""}


def _lookup(action, **kwargs):
	act = str(action or "").strip().lower()
	if act not in LOOKUP_ACTIONS:
		_refuse_action("omnitrack_lookup", act, list(LOOKUP_ACTIONS))
	allowed = LOOKUP_ARGS[act]
	extra = sorted(k for k, v in _clean(kwargs).items() if k not in allowed)
	if extra:
		frappe.throw(_("omnitrack_lookup '{0}' takes only {1}, not {2}.").format(act, ", ".join(allowed), ", ".join(extra)))
	which, fac_action = LOOKUP_ACTIONS[act]
	args = {k: v for k, v in _clean(kwargs).items() if k in allowed}
	return _dispatcher(which)(action=fac_action, **args)


def omnitrack_lookup_run(action: str, **kwargs: Any) -> Any:
	return _quiet(_lookup, action, **kwargs)


def _session(action, **kwargs):
	act = str(action or "").strip().lower()
	if act not in SESSION_WRITES:
		_refuse_action("omnitrack_session", act, SESSION_WRITES)
	return _run_write(_dispatcher("session"), act, _clean(kwargs))


def omnitrack_session_run(action: str, **kwargs: Any) -> Any:
	return _quiet(_session, action, **kwargs)


def _schedule(action, **kwargs):
	act = str(action or "").strip().lower()
	if act not in SCHEDULE_WRITES:
		_refuse_action("omnitrack_schedule", act, SCHEDULE_WRITES)
	return _run_write(_dispatcher("schedule"), act, _clean(kwargs))


def omnitrack_schedule_run(action: str, **kwargs: Any) -> Any:
	return _quiet(_schedule, action, **kwargs)


def _tasks(action, **kwargs):
	act = str(action or "").strip().lower()
	if act not in TASK_WRITES:
		_refuse_action("omnitrack_tasks", act, TASK_WRITES)
	return _run_write(_dispatcher("workspace"), act, _clean(kwargs))


def omnitrack_tasks_run(action: str, **kwargs: Any) -> Any:
	return _quiet(_tasks, action, **kwargs)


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
		"extend": _("Extend the active block by {0} minutes").format(args.get("extend_minutes") or 30),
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

def _schema(fac_cls, actions, keep=None):
	"""The FAC tool's schema, its action list cut to `actions` (and properties to `keep`)."""
	schema = copy.deepcopy(fac_cls().inputSchema)
	props = schema["properties"]
	props["action"]["enum"] = list(actions)
	if keep is not None:
		schema["properties"] = {k: v for k, v in props.items() if k == "action" or k in keep}
	schema["additionalProperties"] = False
	return schema


def _lookup_schema():
	props = {"action": {
		"type": "string",
		"enum": list(LOOKUP_ACTIONS),
		"description": "What to read.",
	}}
	for cls in (fac.OmniTrackWorkspaceTool, fac.OmniTrackScheduleTool, fac.OmniTrackSessionTool):
		for key, prop in cls().inputSchema["properties"].items():
			if key != "action" and key not in props and any(key in a for a in LOOKUP_ARGS.values()):
				props[key] = copy.deepcopy(prop)
	props["status"] = {"type": "string", "description": "For 'get_tasks': only tasks in this status."}
	props["block_name"] = {"type": "string", "description": "For 'get_block': the Planned Work Block ID (e.g. PWB-2026-12440)."}
	return {"type": "object", "required": ["action"], "properties": props, "additionalProperties": False}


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
	"reads ('status', 'get_block', 'get_workspace') are on omnitrack_lookup."
)
TASKS_DESCRIPTION = (
	"Changes Tasks and a block's checklist. "
	"Actions: 'quick_create_task' (creates a Task or ToDo and assigns it; with book_block, also books a block, "
	"which needs block_start and block_end or expected_time: nothing is assumed), "
	"'task_workflow' (applies a status change such as 'Start Work' or 'Close Task'), "
	"'attach_tasks' (adds task references or new checklist items to a block), "
	"'complete_task' (marks a checklist item done, or not done with completed=false)."
)

SPECS = [
	# slug, title, description, schema, function, asks first
	("omnitrack_lookup", "OmniTrack Lookup", LOOKUP_DESCRIPTION, _lookup_schema, omnitrack_lookup_run, False),
	(
		"omnitrack_session", "OmniTrack Session",
		lambda: fac.OmniTrackSessionTool().description + WRITE_NOTE,
		lambda: _schema(fac.OmniTrackSessionTool, SESSION_WRITES),
		omnitrack_session_run, True,
	),
	(
		"omnitrack_schedule", "OmniTrack Schedule",
		lambda: fac.OmniTrackScheduleTool().description + WRITE_NOTE,
		lambda: _schema(fac.OmniTrackScheduleTool, SCHEDULE_WRITES),
		omnitrack_schedule_run, True,
	),
	(
		"omnitrack_tasks", "OmniTrack Tasks", TASKS_DESCRIPTION,
		lambda: _schema(fac.OmniTrackWorkspaceTool, TASK_WRITES, keep=(
			"subject", "project", "priority", "expected_time", "description", "book_block", "block_start",
			"block_end", "work_date", "doctype", "docname", "workflow_action", "block_name",
			"task_refs", "new_task_subjects", "task_ref", "completed", "employee",
		)),
		omnitrack_tasks_run, True,
	),
]


def _text(x):
	return x() if callable(x) else x


def tool_specs():
	"""Each tool as plain data: what Flow's rows and the tests read."""
	return [
		{
			"slug": slug,
			"title": title,
			"description": _text(desc),
			"parameters": schema(),
			"func": func,
			"requires_confirmation": asks,
		}
		for slug, title, desc, schema, func, asks in SPECS
	]


def _build(spec):
	if Tool is None:
		return spec["func"]  # never resolved: Flow is what reads these
	return Tool(
		name=spec["slug"],
		description=spec["description"],
		parameters=spec["parameters"],
		func=spec["func"],
		requires_confirmation=spec["requires_confirmation"],
		confirm_prompt=confirm_prompt if spec["requires_confirmation"] else None,
	)


# Flow Tool rows point their import_path here: omnitrack.flow_tools.<slug>
_BUILT = {spec["slug"]: _build(spec) for spec in tool_specs()}
omnitrack_lookup = _BUILT["omnitrack_lookup"]
omnitrack_session = _BUILT["omnitrack_session"]
omnitrack_schedule = _BUILT["omnitrack_schedule"]
omnitrack_tasks = _BUILT["omnitrack_tasks"]
TOOL_SLUGS = list(_BUILT)


# ------------------------------------------------------------------------------
# The Flow rows: tools and the OmniTrack agent
# ------------------------------------------------------------------------------

AGENT_INSTRUCTIONS = """You help people track their work in OmniTrack: planned work blocks, live work sessions, logged time and tasks.

Before you log, adjust or plan anything, call omnitrack_lookup with action 'get_workspace' and read log_rules: how many days back a person may log, the payroll lock (nothing on or before payroll_closed_through) and the note minimums.

Notes are the person's own words. Never write, pad or improve them. If the notes are too short, say how many words are missing and ask for more.

Assume nothing. Do not pick a start time, a length, the next task or a cancel reason. Ask.

Discarding a session, deleting a logged session and cancelling a block lose work. Say exactly which one before you call the tool.

When a tool refuses, nothing was saved. Tell the person the reason in plain words; do not retry with made-up values.

A person sees and changes only their own work unless they are an OmniTrack manager."""


def flow_ready():
	"""Flow is installed on this site and its DocTypes are there."""
	return (
		Tool is not None
		and "flow" in frappe.get_installed_apps()
		and bool(frappe.db.exists("DocType", "Flow Tool"))
	)


def sync_flow_tools():
	"""Upsert one Flow Tool row per OmniTrack tool. Like Flow's own builtins, an existing row
	takes db.set_value (FlowTool.validate keeps import_path immutable), and its description and
	requires_confirmation are reset every migrate: a write tool always asks first. Its enabled
	box is the admin's and is left alone."""
	for spec in tool_specs():
		import_path = f"omnitrack.flow_tools.{spec['slug']}"
		values = {
			"import_path": import_path,
			"description": spec["description"],
			"requires_confirmation": int(spec["requires_confirmation"]),
			"is_system_generated": 1,
		}
		if frappe.db.exists("Flow Tool", spec["slug"]):
			frappe.db.set_value("Flow Tool", spec["slug"], values)
		else:
			frappe.get_doc({
				"doctype": "Flow Tool",
				"slug": spec["slug"],
				"title": spec["title"],
				"type": "Imported",
				"enabled": 1,
				**values,
			}).insert(ignore_permissions=True)


def sync_flow_agent(model=None):
	"""The OmniTrack agent, picked in Flow's panel. Made once an enabled Flow Model exists;
	after that its instructions follow this file and any missing tool is added back. The model
	and anything else the admin set are left alone. Flow's own agent is never touched."""
	model = model or frappe.db.get_value("Flow Model", {"enabled": 1}, "name")
	if not model:
		return
	if not frappe.db.exists("Flow Agent", AGENT_TITLE):
		frappe.get_doc({
			"doctype": "Flow Agent",
			"title": AGENT_TITLE,
			"model": model,
			"instructions": AGENT_INSTRUCTIONS,
			"max_iterations": AGENT_MAX_ITERATIONS,
			"tools": [{"tool": slug} for slug in TOOL_SLUGS],
			"enabled": 1,
			"is_system_generated": 1,
		}).insert(ignore_permissions=True)
		return
	doc = frappe.get_doc("Flow Agent", AGENT_TITLE)
	if not doc.is_system_generated:
		return  # someone else's agent that happens to share the name
	doc.instructions = AGENT_INSTRUCTIONS
	have = {row.tool for row in doc.tools}
	for slug in TOOL_SLUGS:
		if slug not in have:
			doc.append("tools", {"tool": slug})
	doc.save(ignore_permissions=True)


def sync_flow(model=None):
	"""Everything OmniTrack puts into Flow. A no-op without Flow."""
	if not flow_ready():
		return
	sync_flow_tools()
	sync_flow_agent(model)


def after_app_install(app_name):
	"""Flow installed after OmniTrack: add the tools now, not at the next migrate."""
	if app_name == "flow":
		sync_flow()


def on_flow_model_update(doc, method=None):
	"""The first enabled Flow Model is when the OmniTrack agent can exist."""
	if doc.get("enabled") and flow_ready() and not frappe.db.exists("Flow Agent", AGENT_TITLE):
		sync_flow(doc.name)


def remove_flow_rows():
	"""On uninstall: take out everything OmniTrack put into Flow, so no agent is left pointing
	at a module that is gone. Flow refuses to delete system rows through the document, so this
	goes to the tables, as Frappe's own uninstall does."""
	if not frappe.db.exists("DocType", "Flow Tool"):
		return
	# Our tools on any agent, including ones an admin added them to
	frappe.db.delete("Flow Agent Tool", {"tool": ("in", TOOL_SLUGS)})
	if frappe.db.get_value("Flow Agent", AGENT_TITLE, "is_system_generated"):
		for child in ("Flow Agent Tool", "Flow Agent Knowledge Base"):
			if frappe.db.exists("DocType", child):
				frappe.db.delete(child, {"parent": AGENT_TITLE, "parenttype": "Flow Agent"})
		frappe.db.delete("Flow Agent", {"name": AGENT_TITLE})
	frappe.db.delete("Flow Tool", {"name": ("in", TOOL_SLUGS)})
