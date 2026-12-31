# Copyright (c) 2026, OmmNoMi Automation LLP and contributors
# For license information, please see license.txt

"""The person a planned block is for is on every open task it covers.

omnitrack_plan_work_blocks booked a block for Neha on a task assigned to Nomeshwer: it sat on
her calendar, never showed in her assigned work, and she could not finish the task.

No site, no DB: task_parity.py is pure, and the controller wiring is checked in its source.
Both are loaded by path, so the mutation tests' copy is the one tested.
"""

import importlib.util
import os
import unittest

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("task_parity", os.path.join(APP_DIR, "utils", "task_parity.py"))
task_parity = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(task_parity)
CONTROLLER = open(os.path.join(APP_DIR, "omnitrack", "doctype", "planned_work_block", "planned_work_block.py")).read()
PLANNER = open(os.path.join(APP_DIR, "api", "planner.py")).read()
ACTIONS = open(os.path.join(APP_DIR, "agent_actions.py")).read()

NEHA, NOMESH = "neha@example.com", "nomesh@example.com"


def body_of(src, name):
	if f"\tdef {name}(" in src:
		start = src.index(f"\tdef {name}(")
		end = src.find("\n\tdef ", start + 1)
	else:
		start = src.index(f"def {name}(")
		end = src.find("\ndef ", start + 1)
	return src[start:end if end != -1 else len(src)]


API_TASKS = open(os.path.join(APP_DIR, "api", "tasks.py")).read()


class TestTaskParity(unittest.TestCase):

	def gaps(self, rows, task_assignees=None, todo_owners=None, is_copy=False):
		return task_parity.parity_gaps(NEHA, rows, task_assignees or {}, todo_owners or {}, is_copy)

	def test_someone_elses_task_gets_the_blocks_person_added(self):
		assign, refuse = self.gaps([("Task", "TASK-1", "Open")], {"TASK-1": {NOMESH}})
		self.assertEqual((assign, refuse), (["TASK-1"], []))

	def test_an_unassigned_task_gets_the_blocks_person_too(self):
		self.assertEqual(self.gaps([("Task", "TASK-1", "Open")], {"TASK-1": set()}), (["TASK-1"], []))

	def test_a_task_already_hers_is_left_alone(self):
		self.assertEqual(self.gaps([("Task", "TASK-1", "Open")], {"TASK-1": {NOMESH, NEHA}}), ([], []))

	def test_finished_missing_and_repeated_tasks(self):
		rows = [("Task", "TASK-1", "Completed"), ("Task", "GONE", "Open"), ("Task", "TASK-2", "Open"), ("Task", "TASK-2", "Open"), ("Task", None, "Open")]
		self.assertEqual(self.gaps(rows, {"TASK-1": {NOMESH}, "TASK-2": {NOMESH}}), (["TASK-2"], []))

	def test_someone_elses_todo_is_refused(self):
		self.assertEqual(self.gaps([("ToDo", "TD-1", "Open")], todo_owners={"TD-1": NOMESH}), ([], [("TD-1", NOMESH)]))

	def test_her_own_todo_and_a_copys_todo_pass(self):
		self.assertEqual(self.gaps([("ToDo", "TD-1", "Open")], todo_owners={"TD-1": NEHA}), ([], []))
		# A paired or team copy shows its owner's to-do; the to-do stays the owner's
		self.assertEqual(self.gaps([("ToDo", "TD-1", "Open")], todo_owners={"TD-1": NOMESH}, is_copy=True), ([], []))

	def test_a_copy_still_puts_its_person_on_tasks(self):
		self.assertEqual(self.gaps([("Task", "TASK-1", "Open")], {"TASK-1": {NOMESH}}, is_copy=True), (["TASK-1"], []))

	def test_every_saved_block_is_checked(self):
		"""In the controller, so the UI, assistant, attach and edit paths all pass through it."""
		self.assertIn("\t\tself.sync_primary_task()\n\t\tself.put_person_on_tasks()\n", CONTROLLER)
		body = body_of(CONTROLLER, "put_person_on_tasks")
		# Frappe's own Assign To: it checks the caller may read the task and keeps other assignees
		self.assertIn('add_assignment({"doctype": "Task", "name": name, "assign_to": [self.employee]})', body)
		self.assertIn("frappe.throw(", body)
		self.assertIn("frappe.ValidationError", body)
		self.assertIn("is_copy=bool(self.paired_block)", body)
		# Assignees come from both the _assign list and open ToDos
		self.assertIn('set(json.loads(t._assign or "[]"))', body)
		self.assertIn("task_assignees[td.reference_name].add(td.allocated_to)", body)

	def test_only_new_rows_are_checked(self):
		"""An unrelated save must not put back someone a task was later taken off."""
		body = body_of(CONTROLLER, "put_person_on_tasks")
		self.assertIn("known = set() if before is None or before.employee != self.employee else {r.work_item for r in before.get(\"tasks\") or []}", body)
		self.assertIn("if r.work_item not in known", body)

	def test_the_result_says_who_was_added(self):
		self.assertIn('"added_to_tasks": doc.flags.added_to_tasks or [],', PLANNER)
		self.assertIn('"added_to_tasks": res.get("added_to_tasks") or [],', ACTIONS)

	def test_create_assigned_work_permission_defense(self):
		"""Users without Task docperm must not crash with PermissionError when creating work."""
		body = body_of(PLANNER, "_create_assigned_work")
		self.assertIn("can_use_task", body)
		self.assertIn('frappe.has_permission("Task"', body)

	def test_controller_guards_against_task_assignment_permission_error(self):
		"""When employee lacks Task permission, put_person_on_tasks must catch assignment errors."""
		body = body_of(CONTROLLER, "put_person_on_tasks")
		self.assertIn("try:\n\t\t\t\t\tadd_assignment", body)

	def test_task_form_returns_description(self):
		"""_task_form must include description in its returned dict."""
		body = body_of(API_TASKS, "_task_form")
		self.assertIn('"description": doc.get("description") or "",', body)

	def test_task_edit_and_update_accept_description(self):
		"""_edit_task_doc, update_task, and update_block_task must accept and persist description."""
		edit_body = body_of(API_TASKS, "_edit_task_doc")
		self.assertIn("description=None", edit_body)
		self.assertIn("doc.description = plain_to_html(description)", edit_body)
		update_body = body_of(API_TASKS, "update_task")
		self.assertIn("description=None", update_body)
		self.assertIn("_edit_task_doc(doc, _clean_subject(subject), due_date, priority, description)", update_body)
		block_task_body = body_of(API_TASKS, "update_block_task")
		self.assertIn("description=None", block_task_body)
		self.assertIn("row.subject = _edit_task_doc(doc, subject, due_date, priority, description)", block_task_body)


_pspec = importlib.util.spec_from_file_location("plain_html", os.path.join(APP_DIR, "utils", "plain_html.py"))
plain_html = importlib.util.module_from_spec(_pspec)
_pspec.loader.exec_module(plain_html)


class TestPlainDescription(unittest.TestCase):
	"""The form's plain-text description, stored in a Task's HTML field."""

	def test_lines_and_paragraphs_survive(self):
		self.assertEqual(plain_html.plain_to_html("Step one\nStep two\n\nNotes"), "<p>Step one<br>Step two</p><p>Notes</p>")

	def test_text_is_escaped(self):
		self.assertEqual(plain_html.plain_to_html("a < b & <script>"), "<p>a &lt; b &amp; &lt;script&gt;</p>")

	def test_empty_clears(self):
		self.assertEqual(plain_html.plain_to_html("  \n "), "")

	def test_formatting_is_rich_and_plain_is_not(self):
		self.assertFalse(plain_html.is_rich('<div class="ql-editor"><p>One<br>two</p></div>'))
		self.assertFalse(plain_html.is_rich(""))
		for rich in ('<p><a href="x">link</a></p>', "<ul><li>a</li></ul>", '<img src="x">', "<p><strong>b</strong></p>"):
			self.assertTrue(plain_html.is_rich(rich), rich)

	def test_a_rich_description_is_never_overwritten(self):
		body = body_of(API_TASKS, "_edit_task_doc")
		self.assertLess(body.index("if is_rich(doc.description):"), body.index("doc.description = plain_to_html(description)"))

	def test_a_todo_description_is_only_its_title(self):
		body = body_of(API_TASKS, "_edit_task_doc")
		todo = body[body.index("elif subject is not None:"):]
		self.assertNotIn("description)", todo.split("if due_date")[0])


if __name__ == "__main__":
	unittest.main()
