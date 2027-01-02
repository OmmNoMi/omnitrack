# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

"""OmniTrack's Frappe Flow tools ask before they change anything, and never do more than they say.

Flow asks the person first only for a tool marked requires_confirmation, as a whole. So the tool
that runs without asking (lookup) must never reach a write, and every write must sit on a tool
that asks.

No site and no DB: the tools are Frappe's own Tool objects; the dispatchers in agent_actions and
frappe.db are replaced, so this runs in test:fixtures.
"""

import ast
import inspect
import unittest
from unittest.mock import MagicMock, patch

import frappe
from frappe.flow import Tool, ToolContext

from omnitrack import agent_actions, hooks, install
from omnitrack import flow_tools as ft

WRITE_TOOLS = {"session": ft.SESSION_WRITES, "schedule": ft.SCHEDULE_WRITES, "tasks": ft.TASK_WRITES}


class Refused(Exception):
	pass


def _throw(msg, *args, **kwargs):
	raise Refused(msg)


def hooked(path):
	module, _sep, attr = path.rpartition(".")
	assert module == "omnitrack.flow_tools", path
	return getattr(ft, attr)


def actions_of(dispatcher):
	"""Every action a dispatcher compares `act` with, read from its source."""
	found = set()
	for node in ast.walk(ast.parse(inspect.getsource(dispatcher))):
		if isinstance(node, ast.Compare) and isinstance(node.left, ast.Name) and node.left.id == "act":
			for part in ast.walk(node.comparators[0]):
				if isinstance(part, ast.Constant):
					found.add(part.value)
	return found


class FlowCase(unittest.TestCase):
	def setUp(self):
		self.sent = []

		def dispatcher(which):
			def run(action, **kwargs):
				self.sent.append((which, action, kwargs))
				return {"ok": action}

			return run

		patches = [
			patch.object(ft, "_", side_effect=lambda msg: msg),
			patch.object(ft.frappe, "throw", side_effect=_throw),
		] + [patch.object(agent_actions, name, dispatcher(which)) for which, name in ft.DISPATCHERS.items()]
		for p in patches:
			p.start()
			self.addCleanup(p.stop)

	def call(self, tool, **kwargs):
		ctx = ToolContext(session_id="s", agent="omnitrack/assistant", user="u@x")
		return tool(ctx=ctx, **kwargs)


class TestTheToolsFlowSees(FlowCase):
	def test_every_hook_names_a_real_tool(self):
		tools = [hooked(path) for path in hooks.flow_tools]
		self.assertEqual([t.name for t in tools], ["lookup", "session", "schedule", "tasks"])
		for path, tool in zip(hooks.flow_tools, tools):
			self.assertIsInstance(tool, Tool)
			self.assertEqual(path.rpartition(".")[2], tool.name)
			self.assertTrue(tool.description.strip())
			self.assertFalse(tool.parameters["additionalProperties"])
		for path in hooks.flow_agents:
			self.assertTrue(callable(hooked(path)))

	def test_only_the_lookup_runs_without_asking(self):
		for path in hooks.flow_tools:
			tool = hooked(path)
			if tool.name == "lookup":
				self.assertIs(tool.requires_confirmation, False)
			else:
				self.assertIs(tool.requires_confirmation, True, tool.name)
				self.assertIs(tool.confirm_prompt, ft.confirm_prompt, tool.name)

	def test_every_action_is_on_exactly_one_tool(self):
		"""A new action in agent_actions has to be put on a tool, as a read or as a write."""
		reads = {}
		for which, action in ft.LOOKUP_ACTIONS.values():
			reads.setdefault(which, set()).add(action)
		writes = {"session": ft.SESSION_WRITES, "schedule": ft.SCHEDULE_WRITES, "workspace": ft.TASK_WRITES}
		for which, name in ft.DISPATCHERS.items():
			known = actions_of(getattr(self.real, name))
			self.assertFalse(reads[which] & set(writes[which]), which)
			offered = reads[which] | set(writes[which])
			self.assertLessEqual(offered, known, f"{which}: offered but not dispatched")
			self.assertLessEqual(known - offered, self.ALIASES, f"{which}: dispatched but on no tool")

	# Second spellings a dispatcher also takes; the tools offer one of each
	ALIASES = {"add_line", "get", "workspace", "tasks", "create_task", "workflow", "plan_vs_actual", "reconciliation"}

	def setUp(self):
		self.real = type("Real", (), {n: staticmethod(getattr(agent_actions, n)) for n in ft.DISPATCHERS.values()})
		super().setUp()

	def test_the_schemas_offer_what_the_tools_run(self):
		self.assertEqual(ft.lookup.parameters["properties"]["action"]["enum"], list(ft.LOOKUP_ACTIONS))
		for name, writes in WRITE_TOOLS.items():
			tool = getattr(ft, name)
			self.assertEqual(tool.parameters["properties"]["action"]["enum"], list(writes))
			for action in writes:
				self.assertIn(f"'{action}'", tool.description, f"{name} does not say what '{action}' does")

	def test_every_parameter_is_one_the_dispatcher_takes(self):
		for name, which in (("session", "session"), ("schedule", "schedule"), ("tasks", "workspace")):
			takes = set(inspect.signature(getattr(self.real, ft.DISPATCHERS[which])).parameters)
			self.assertLessEqual(set(getattr(ft, name).parameters["properties"]), takes, name)
		for action, (which, _target) in ft.LOOKUP_ACTIONS.items():
			takes = set(inspect.signature(getattr(self.real, ft.DISPATCHERS[which])).parameters)
			self.assertLessEqual(set(ft.LOOKUP_ARGS[action]), takes, action)
			self.assertLessEqual(set(ft.LOOKUP_ARGS[action]), set(ft.LOOKUP_PROPERTIES), action)

	def test_the_cancel_reasons_are_the_doctypes(self):
		self.assertTrue(agent_actions.CANCEL_REASONS)
		self.assertEqual(ft.SCHEDULE_PROPERTIES["cancel_reason"]["enum"], agent_actions.CANCEL_REASONS)


class TestRunningThem(FlowCase):
	def test_the_lookup_routes_each_read(self):
		for action, (which, target) in ft.LOOKUP_ACTIONS.items():
			self.sent.clear()
			self.call(ft.lookup, action=action)
			self.assertEqual(self.sent, [(which, target, {})])

	def test_the_lookup_drops_empty_values(self):
		self.call(ft.lookup, action="Analytics", from_date="2026-12-01", to_date="", employee=None, hours=None)
		self.assertEqual(self.sent, [("workspace", "analytics", {"from_date": "2026-12-01"})])

	def test_the_lookup_never_writes(self):
		for action in [a for writes in WRITE_TOOLS.values() for a in writes] + ["plan_blocks", ""]:
			with self.assertRaises(Refused, msg=action):
				self.call(ft.lookup, action=action)
		self.assertEqual(self.sent, [])

	def test_the_lookup_refuses_write_values(self):
		with self.assertRaisesRegex(Refused, "hours, notes"):
			self.call(ft.lookup, action="status", notes="x", hours=2)
		self.assertEqual(self.sent, [])

	def test_a_write_reaches_its_dispatcher(self):
		self.call(ft.session, action="log", hours=1.5, notes="n", task="")
		self.call(ft.schedule, action="extend", extend_minutes=15)
		self.call(ft.tasks, action="complete_task", task_ref="T-9", completed=False)
		self.assertEqual(self.sent, [
			("session", "log", {"hours": 1.5, "notes": "n"}),
			("schedule", "extend", {"extend_minutes": 15}),
			("workspace", "complete_task", {"task_ref": "T-9", "completed": False}),
		])

	def test_a_write_tool_points_a_read_to_the_lookup(self):
		for name in WRITE_TOOLS:
			with self.assertRaisesRegex(Refused, "use the lookup tool"):
				self.call(getattr(ft, name), action="status")
		self.assertEqual(self.sent, [])


class TestWhatThePersonIsAsked(FlowCase):
	def test_every_write_has_its_own_words(self):
		for writes in WRITE_TOOLS.values():
			for action in writes:
				self.assertNotEqual(ft.confirm_prompt({"action": action}), action)

	def test_the_notes_are_shown_in_full(self):
		notes = "Reviewed the ledger with the client. " * 40
		text = ft.confirm_prompt({"action": "log", "notes": notes, "hours": 2, "task": ""})
		self.assertIn("Log finished work", text)
		self.assertIn(notes, text)
		self.assertIn("Hours: 2", text)
		self.assertNotIn("Task", text)

	def test_what_is_lost_is_said(self):
		self.assertIn("Nothing of it is saved", ft.confirm_prompt({"action": "discard"}))
		self.assertIn("cannot be undone", ft.confirm_prompt({"action": "delete"}))

	def test_the_details_are_named(self):
		self.assertIn("Extend block PWB-7 by 15 minutes", ft.confirm_prompt({"action": "extend", "block_name": "PWB-7", "extend_minutes": 15}))
		self.assertIn("Extend the block being timed by 30 minutes", ft.confirm_prompt({"action": "extend"}))
		text = ft.confirm_prompt({"action": "task_workflow", "workflow_action": "Close Task", "docname": "T-9"})
		self.assertIn("Apply 'Close Task' to Task T-9", text)
		self.assertIn("Completed: No", ft.confirm_prompt({"action": "complete_task", "completed": False}))
		blocks = [{"start_time": "09:00", "project": "P1"}, {"start_time": "11:00", "project": ""}]
		text = ft.confirm_prompt({"action": "plan", "blocks": blocks})
		self.assertIn("Plan 2 work block(s)", text)
		self.assertIn("Blocks: start_time: 09:00, project: P1; start_time: 11:00", text)


class TestTheAgentAndUninstall(unittest.TestCase):
	def use(self, db):
		frappe.local.db = db
		self.addCleanup(lambda: setattr(frappe.local, "db", None))

	def test_no_agent_without_an_enabled_model(self):
		db = MagicMock()
		db.get_value.return_value = None
		self.use(db)
		self.assertEqual(ft.agents(), [])
		self.assertEqual(db.get_value.call_args.args[:2], ("Flow Model", {"enabled": 1}))

	def test_the_agent_has_every_tool(self):
		db = MagicMock()
		db.get_value.return_value = "a-model"
		self.use(db)
		(agent,) = ft.agents()
		self.assertEqual((agent.name, agent.model), ("omnitrack/assistant", "a-model"))
		self.assertEqual(list(agent.tools), [hooked(path) for path in hooks.flow_tools])
		self.assertFalse(agent.auto_approve)
		self.assertIn("Never write, pad or improve them", agent.instructions)

	def test_uninstall_takes_out_our_rows_and_only_ours(self):
		db = MagicMock()
		self.use(db)
		rows = {"Flow Tool": ["omnitrack/lookup", "omnitrack/session"], "Flow Agent": ["omnitrack/assistant"]}
		with (
			patch.object(install.frappe, "get_all", side_effect=lambda dt, **kw: rows[dt]) as get_all,
			patch.object(install.frappe, "delete_doc") as delete_doc,
		):
			install.before_uninstall()
		for call in get_all.call_args_list:
			self.assertEqual(call.kwargs["filters"], {"name": ("like", "omnitrack/%"), "is_system_generated": 1})
		db.delete.assert_called_once_with("Flow Agent Tool", {"tool": ("in", rows["Flow Tool"])})
		self.assertEqual(
			[c.args for c in delete_doc.call_args_list],
			[("Flow Agent", "omnitrack/assistant"), ("Flow Tool", "omnitrack/lookup"), ("Flow Tool", "omnitrack/session")],
		)

	def test_uninstall_on_a_frappe_without_flow_does_nothing(self):
		db = MagicMock()
		db.exists.return_value = None
		self.use(db)
		with patch.object(install.frappe, "get_all") as get_all, patch.object(install.frappe, "delete_doc") as delete_doc:
			install.before_uninstall()
		get_all.assert_not_called()
		delete_doc.assert_not_called()
		db.delete.assert_not_called()


if __name__ == "__main__":
	unittest.main()
