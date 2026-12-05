# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

"""OmniTrack's Frappe Flow tools ask before they change anything, and a refusal changes nothing.

Flow asks the person first only for a tool marked requires_confirmation, as a whole. So the
tool that runs without asking (omnitrack_lookup) must never reach a write, and every write must
sit on a tool that asks. Flow also turns a tool's exception into text and lets the request
commit, so a write refused halfway must be rolled back by the tool itself.

No site, no DB, no Flow: a stand-in `flow` module gives the Tool class Flow's shape, and the FAC
dispatchers and frappe.db are replaced, so this runs in test:fixtures.
"""

import dataclasses
import importlib
import re
import sys
import types
import unittest
from collections.abc import Callable
from typing import Any
from unittest.mock import patch

import frappe

# Flow's own rules for a Flow Tool row (flow/flow/doctype/flow_tool/flow_tool.py)
FLOW_SLUG = re.compile(r"^[a-z][a-z0-9_]*$")
FLOW_IMPORT_PATH = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)+$")


@dataclasses.dataclass
class StubTool:
	"""flow.lib.tool.Tool's fields, without its pydantic wrapper."""

	name: str
	description: str
	parameters: dict
	func: Callable
	requires_confirmation: bool = False
	confirm_prompt: Callable[[dict], str] | None = None

	def __call__(self, **kwargs: Any) -> Any:
		return self.func(**kwargs)


def load_with_flow():
	"""omnitrack.flow_tools as it loads on a site where Flow is installed."""
	sys.modules["flow"] = types.SimpleNamespace(Tool=StubTool)
	sys.modules.pop("omnitrack.flow_tools", None)
	try:
		return importlib.import_module("omnitrack.flow_tools")
	finally:
		sys.modules.pop("flow", None)


class Refused(Exception):
	pass


def _throw(msg, exc=None, *args, **kwargs):
	frappe.local.message_log.append({"message": msg})
	raise Refused(msg)


class FakeDB:
	"""Records savepoint calls; `commit_inside` makes the write commit, as some OmniTrack writes do."""

	def __init__(self):
		self.calls = []
		self.before_commit = types.SimpleNamespace(add=self._add_commit)
		self.before_rollback = types.SimpleNamespace(add=self._add_rollback)
		self.on_commit, self.on_rollback = [], []

	def _add_commit(self, fn):
		self.on_commit.append(fn)

	def _add_rollback(self, fn):
		self.on_rollback.append(fn)

	def savepoint(self, name):
		self.calls.append(("savepoint", name))

	def rollback(self, save_point=None):
		self.calls.append(("rollback", save_point))

	def release_savepoint(self, name):
		self.calls.append(("release", name))

	def commit(self):
		for fn in self.on_commit:
			fn()
		self.calls.append(("commit", None))


class TestFlowTools(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		cls.ft = load_with_flow()
		from omnitrack import fac

		cls.fac = fac

	def setUp(self):
		self.db = FakeDB()
		self.sent = []
		frappe.local.message_log = []
		frappe.local.db = self.db
		ft = self.ft

		def dispatcher(which):
			def run(action, **kwargs):
				self.sent.append((which, action, kwargs))
				if kwargs.get("employee") == "fail@x":
					frappe.throw("Not logged. Say how long.")
				if kwargs.get("employee") == "commit@x":
					self.db.commit()
					raise Refused("failed after its commit")
				return {"ok": action}
			return run

		patches = [
			patch.object(ft, "_", side_effect=lambda msg: msg),
			patch.object(ft.frappe, "throw", side_effect=_throw),
			patch.object(ft.frappe, "generate_hash", return_value="abc"),
		] + [patch.object(self.fac, name, dispatcher(which)) for which, name in ft.DISPATCHERS.items()]
		for p in patches:
			p.start()
			self.addCleanup(p.stop)
		self.addCleanup(lambda: setattr(frappe.local, "db", None))

	def tools(self):
		return {s["slug"]: s for s in self.ft.tool_specs()}

	# -- The tools Flow sees ---------------------------------------------------------------

	def test_each_tool_is_a_flow_tool_at_its_import_path(self):
		self.assertEqual(self.ft.TOOL_SLUGS, ["omnitrack_lookup", "omnitrack_session", "omnitrack_schedule", "omnitrack_tasks"])
		for slug, spec in self.tools().items():
			self.assertRegex(slug, FLOW_SLUG)
			self.assertRegex(f"omnitrack.flow_tools.{slug}", FLOW_IMPORT_PATH)
			tool = getattr(self.ft, slug)
			self.assertIsInstance(tool, StubTool, f"{slug} is not a Flow Tool")
			self.assertEqual(tool.name, slug)
			self.assertEqual(tool.parameters, spec["parameters"])
			self.assertTrue(spec["description"].strip())
			self.assertFalse(spec["parameters"]["additionalProperties"])

	def test_without_flow_the_module_still_loads(self):
		sys.modules.pop("omnitrack.flow_tools", None)
		try:
			ft = importlib.import_module("omnitrack.flow_tools")
			self.assertIsNone(ft.Tool)
			self.assertTrue(callable(ft.omnitrack_lookup))
			with patch.object(ft.frappe, "get_installed_apps", return_value=["frappe", "flow"]):
				self.assertFalse(ft.flow_ready())
		finally:
			sys.modules.pop("omnitrack.flow_tools", None)
			sys.modules["omnitrack.flow_tools"] = self.ft

	def test_only_the_lookup_runs_without_asking(self):
		for slug in self.tools():
			tool = getattr(self.ft, slug)
			if slug == "omnitrack_lookup":
				self.assertFalse(tool.requires_confirmation)
				self.assertIsNone(tool.confirm_prompt)
			else:
				self.assertTrue(tool.requires_confirmation, f"{slug} changes data and must ask first")
				self.assertIs(tool.confirm_prompt, self.ft.confirm_prompt)

	def test_every_fac_action_is_on_exactly_one_flow_tool(self):
		fac_actions = set()
		for cls in (self.fac.OmniTrackSessionTool, self.fac.OmniTrackScheduleTool, self.fac.OmniTrackWorkspaceTool):
			fac_actions |= set(cls().inputSchema["properties"]["action"]["enum"])
		writes = [self.ft.SESSION_WRITES, self.ft.SCHEDULE_WRITES, self.ft.TASK_WRITES]
		reads = {fac_action for _which, fac_action in self.ft.LOOKUP_ACTIONS.values()}
		flat = [a for w in writes for a in w] + sorted(reads)
		self.assertEqual(sorted(flat), sorted(fac_actions))
		self.assertEqual(len(flat), len(set(flat)), "an action is on two tools")

	def test_schema_enums_are_the_tools_own_actions(self):
		tools = self.tools()
		self.assertEqual(tools["omnitrack_lookup"]["parameters"]["properties"]["action"]["enum"], list(self.ft.LOOKUP_ACTIONS))
		for slug, writes, cls in [
			("omnitrack_session", self.ft.SESSION_WRITES, self.fac.OmniTrackSessionTool),
			("omnitrack_schedule", self.ft.SCHEDULE_WRITES, self.fac.OmniTrackScheduleTool),
			("omnitrack_tasks", self.ft.TASK_WRITES, self.fac.OmniTrackWorkspaceTool),
		]:
			props = tools[slug]["parameters"]["properties"]
			self.assertEqual(props["action"]["enum"], list(writes))
			fac_props = cls().inputSchema["properties"]
			for key, prop in props.items():
				if key != "action":
					self.assertEqual(prop, fac_props[key], f"{slug}.{key} drifted from the FAC schema")
		# The cancel reasons stay the DocType's
		cancel = tools["omnitrack_schedule"]["parameters"]["properties"]["cancel_reason"]["enum"]
		self.assertEqual(cancel, self.fac.CANCEL_REASONS)

	# -- The lookup never writes -----------------------------------------------------------

	def test_lookup_refuses_every_write(self):
		for action in self.ft.SESSION_WRITES + self.ft.SCHEDULE_WRITES + self.ft.TASK_WRITES + ("plan_blocks", ""):
			with self.subTest(action=action), self.assertRaises(Refused):
				self.ft.omnitrack_lookup(action=action)
		self.assertEqual(self.sent, [], "the lookup reached a dispatcher with a write")

	def test_lookup_takes_no_write_arguments(self):
		with self.assertRaises(Refused) as e:
			self.ft.omnitrack_lookup(action="status", notes="smuggled in", hours=2)
		self.assertIn("hours, notes", str(e.exception))
		self.assertEqual(self.sent, [])

	def test_lookup_routes_each_read(self):
		self.ft.omnitrack_lookup(action="status", employee="a@x", block_name="")
		self.ft.omnitrack_lookup(action="get_block", block_name="PWB-1")
		self.ft.omnitrack_lookup(action="get_tasks", status="Open")
		self.ft.omnitrack_lookup(action="Analytics", from_date="2026-12-01", to_date="2026-12-05")
		self.assertEqual(self.sent, [
			("session", "status", {"employee": "a@x"}),
			("schedule", "get_block", {"block_name": "PWB-1"}),
			("workspace", "get_tasks", {"status": "Open"}),
			("workspace", "analytics", {"from_date": "2026-12-01", "to_date": "2026-12-05"}),
		])
		self.assertEqual(self.db.calls, [], "a read needs no savepoint")

	# -- Writes ----------------------------------------------------------------------------

	def test_write_tools_refuse_reads_and_point_to_the_lookup(self):
		for tool, action in [("omnitrack_session", "status"), ("omnitrack_schedule", "get_block"), ("omnitrack_tasks", "get_workspace"), ("omnitrack_tasks", "analytics")]:
			with self.subTest(tool=tool, action=action), self.assertRaises(Refused) as e:
				getattr(self.ft, tool)(action=action)
			self.assertIn("omnitrack_lookup", str(e.exception))
		self.assertEqual(self.sent, [])

	def test_write_routes_to_its_dispatcher(self):
		self.ft.omnitrack_session(action="log", hours=1.5, notes="Wrote the Flow adapter", task=None)
		self.ft.omnitrack_schedule(action="cancel", block_name="PWB-1", cancel_reason="Other")
		self.ft.omnitrack_tasks(action="complete_task", block_name="PWB-1", task_ref="T-1", completed=False)
		self.assertEqual(self.sent, [
			("session", "log", {"hours": 1.5, "notes": "Wrote the Flow adapter"}),
			("schedule", "cancel", {"block_name": "PWB-1", "cancel_reason": "Other"}),
			("workspace", "complete_task", {"block_name": "PWB-1", "task_ref": "T-1", "completed": False}),
		])
		self.assertEqual(self.db.calls.count(("release", "omnitrack_flow_abc")), 3)

	def test_a_refused_write_is_rolled_back_and_raised(self):
		with self.assertRaises(Refused):
			self.ft.omnitrack_session(action="log", employee="fail@x", notes="x")
		self.assertEqual(self.db.calls, [("savepoint", "omnitrack_flow_abc"), ("rollback", "omnitrack_flow_abc")])
		self.assertEqual(frappe.local.message_log, [], "the refusal would also pop up behind the chat")

	def test_after_a_commit_the_gone_savepoint_is_left_alone(self):
		with self.assertRaises(Refused):
			self.ft.omnitrack_schedule(action="plan", employee="commit@x", blocks=[])
		self.assertEqual(self.db.calls, [("savepoint", "omnitrack_flow_abc"), ("commit", None)])

	def test_a_refusal_keeps_earlier_messages(self):
		frappe.local.message_log.append({"message": "from before"})
		with self.assertRaises(Refused):
			self.ft.omnitrack_lookup(action="delete")
		self.assertEqual(frappe.local.message_log, [{"message": "from before"}])

	# -- What the person approves ----------------------------------------------------------

	def test_confirm_prompt_says_what_happens_and_shows_the_notes_in_full(self):
		notes = "Reviewed the Meet dialog PR, posted request changes with fourteen points and the missing tests."
		text = self.ft.confirm_prompt({"action": "log", "hours": 1.5, "notes": notes, "task": "", "employee": None})
		lines = text.split("\n")
		self.assertEqual(lines[0], "Log finished work")
		self.assertIn(f"Notes: {notes}", lines)
		self.assertIn("Hours: 1.5", lines)
		self.assertFalse(any(line.startswith(("Task", "Employee")) for line in lines), "empty values are not shown")

	def test_confirm_prompt_warns_before_losing_work(self):
		self.assertIn("Nothing of it is saved", self.ft.confirm_prompt({"action": "discard"}))
		self.assertIn("cannot be undone", self.ft.confirm_prompt({"action": "delete", "session_name": "S-1"}))
		self.assertEqual(
			self.ft.confirm_prompt({"action": "task_workflow", "workflow_action": "Close Task", "doctype": "Task", "docname": "T-9"}).split("\n")[0],
			"Apply 'Close Task' to Task T-9",
		)
		self.assertIn("Completed: No", self.ft.confirm_prompt({"action": "complete_task", "completed": False}))
		self.assertTrue(self.ft.confirm_prompt({"action": "plan", "blocks": [{"start_time": "10:00:00"}, {"start_time": "11:00:00"}]}).startswith("Plan 2 work block(s)"))

	def test_every_write_has_its_own_words(self):
		for action in self.ft.SESSION_WRITES + self.ft.SCHEDULE_WRITES + self.ft.TASK_WRITES:
			self.assertNotEqual(self.ft.confirm_prompt({"action": action}).split("\n")[0], action, f"'{action}' has no plain words")


class RowsDB:
	"""Just enough of frappe.db for the Flow rows: `rows` maps (doctype, name) to its values."""

	def __init__(self, rows=None, model=None):
		self.rows = dict(rows or {})
		self.model = model
		self.calls = []

	def exists(self, doctype, name=None):
		if doctype == "DocType":
			return name in ("Flow Tool", "Flow Agent", "Flow Agent Tool", "Flow Agent Knowledge Base")
		return (doctype, name) in self.rows

	def get_value(self, doctype, filters, field):
		if doctype == "Flow Model":
			return self.model
		return (self.rows.get((doctype, filters)) or {}).get(field)

	def set_value(self, doctype, name, values):
		self.calls.append(("set_value", doctype, name, values))
		self.rows[(doctype, name)].update(values)

	def delete(self, doctype, filters):
		self.calls.append(("delete", doctype, filters))


class FakeDoc(frappe._dict):
	def __init__(self, store, values):
		super().__init__(values)
		self.store = store

	def insert(self, ignore_permissions=False):
		self.store.append(("insert", dict(self)))
		return self

	def save(self, ignore_permissions=False):
		self.store.append(("save", dict(self)))
		return self

	def append(self, table, row):
		self.setdefault(table, []).append(frappe._dict(row))


class TestFlowRows(unittest.TestCase):
	"""What OmniTrack writes into Flow's DocTypes on migrate, and takes out on uninstall."""

	@classmethod
	def setUpClass(cls):
		cls.ft = load_with_flow()

	def use(self, db, docs=None):
		self.saved = []
		docs = docs or {}
		frappe.local.db = db
		self.addCleanup(lambda: setattr(frappe.local, "db", None))

		def get_doc(arg, name=None):
			if isinstance(arg, dict):
				return FakeDoc(self.saved, arg)
			return FakeDoc(self.saved, docs[(arg, name)])

		for p in [
			patch.object(self.ft.frappe, "get_doc", side_effect=get_doc),
			patch.object(self.ft.frappe, "get_installed_apps", return_value=["frappe", "flow", "omnitrack"]),
		]:
			p.start()
			self.addCleanup(p.stop)

	def test_new_tools_are_inserted_as_imported_system_rows(self):
		self.use(RowsDB())
		self.ft.sync_flow_tools()
		inserted = [values for kind, values in self.saved if kind == "insert"]
		self.assertEqual([r["slug"] for r in inserted], self.ft.TOOL_SLUGS)
		for row in inserted:
			self.assertEqual((row["type"], row["is_system_generated"], row["enabled"]), ("Imported", 1, 1))
			self.assertEqual(row["import_path"], f"omnitrack.flow_tools.{row['slug']}")
			self.assertEqual(row["requires_confirmation"], int(row["slug"] != "omnitrack_lookup"))
			self.assertFalse(row.get("code"), "an Imported tool has no code")

	def test_an_existing_tool_is_refreshed_but_keeps_its_enabled_box(self):
		rows = {("Flow Tool", slug): {"enabled": 0, "requires_confirmation": 0, "description": "old"} for slug in self.ft.TOOL_SLUGS}
		db = RowsDB(rows)
		self.use(db)
		self.ft.sync_flow_tools()
		self.assertEqual(self.saved, [], "an existing row goes through set_value: FlowTool.validate refuses a changed import_path")
		for slug in self.ft.TOOL_SLUGS:
			row = db.rows[("Flow Tool", slug)]
			self.assertEqual(row["enabled"], 0, "the admin turned it off")
			self.assertEqual(row["requires_confirmation"], int(slug != "omnitrack_lookup"), "a write tool always asks again")
			self.assertNotEqual(row["description"], "old")

	def test_no_agent_without_an_enabled_model(self):
		self.use(RowsDB(model=None))
		self.ft.sync_flow_agent()
		self.assertEqual(self.saved, [])

	def test_the_agent_is_made_with_every_tool(self):
		self.use(RowsDB(model="claude"))
		self.ft.sync_flow_agent()
		(kind, agent), = self.saved
		self.assertEqual((kind, agent["title"], agent["model"], agent["is_system_generated"]), ("insert", "OmniTrack", "claude", 1))
		self.assertEqual([t["tool"] for t in agent["tools"]], self.ft.TOOL_SLUGS)
		self.assertIn("Never write, pad or improve them", agent["instructions"])

	def test_our_agent_gets_its_missing_tools_back_and_keeps_its_model(self):
		doc = {"title": "OmniTrack", "model": "admin-picked", "is_system_generated": 1, "instructions": "old",
			"tools": [frappe._dict(tool="omnitrack_lookup"), frappe._dict(tool="someone_elses")]}
		self.use(RowsDB({("Flow Agent", "OmniTrack"): {}}, model="claude"), {("Flow Agent", "OmniTrack"): doc})
		self.ft.sync_flow_agent()
		(kind, agent), = self.saved
		self.assertEqual((kind, agent["model"]), ("save", "admin-picked"))
		self.assertEqual([t["tool"] for t in agent["tools"]], ["omnitrack_lookup", "someone_elses", "omnitrack_session", "omnitrack_schedule", "omnitrack_tasks"])
		self.assertEqual(agent["instructions"], self.ft.AGENT_INSTRUCTIONS)

	def test_an_agent_someone_else_named_omnitrack_is_left_alone(self):
		doc = {"title": "OmniTrack", "is_system_generated": 0, "tools": []}
		self.use(RowsDB({("Flow Agent", "OmniTrack"): {}}, model="claude"), {("Flow Agent", "OmniTrack"): doc})
		self.ft.sync_flow_agent()
		self.assertEqual(self.saved, [])

	def test_uninstall_takes_out_our_rows_and_only_ours(self):
		db = RowsDB({("Flow Agent", "OmniTrack"): {"is_system_generated": 1}})
		self.use(db)
		self.ft.remove_flow_rows()
		deleted = [(c[1], c[2]) for c in db.calls if c[0] == "delete"]
		slugs = ("in", self.ft.TOOL_SLUGS)
		self.assertEqual(deleted[0], ("Flow Agent Tool", {"tool": slugs}), "our tools come off every agent first")
		self.assertIn(("Flow Agent", {"name": "OmniTrack"}), deleted)
		self.assertEqual(deleted[-1], ("Flow Tool", {"name": slugs}))
		for doctype, filters in deleted:
			self.assertTrue(filters, f"{doctype}: a delete with no filter empties the table")

	def test_uninstall_keeps_an_agent_someone_else_made(self):
		db = RowsDB({("Flow Agent", "OmniTrack"): {"is_system_generated": 0}})
		self.use(db)
		self.ft.remove_flow_rows()
		self.assertNotIn("Flow Agent", [c[1] for c in db.calls if c[0] == "delete"])


if __name__ == "__main__":
	unittest.main()
