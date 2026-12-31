"""The importer is a command-line tool: nothing in it may be called over the web."""

import ast
import unittest
from pathlib import Path

IMPORTER = Path(__file__).parent.parent / "importer.py"


class TestImporterAccess(unittest.TestCase):
	def test_no_importer_function_is_whitelisted(self):
		tree = ast.parse(IMPORTER.read_text())
		open_to_web = [
			node.name
			for node in ast.walk(tree)
			if isinstance(node, ast.FunctionDef) and any("whitelist" in ast.unparse(d) for d in node.decorator_list)
		]
		self.assertEqual(open_to_web, [])
