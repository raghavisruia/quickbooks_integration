"""Gate scripts: P1-S14."""

import importlib.util
import os
import textwrap

from frappe.tests import IntegrationTestCase

SCRIPTS_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "scripts")


def load_script(name: str):
	spec = importlib.util.spec_from_file_location(name, os.path.join(SCRIPTS_DIR, f"{name}.py"))
	module = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(module)
	return module


SPEC_SAMPLE = """
### Phase 1: Base

| ID | Scenario |
|---|---|
| P1-S01 | First. |
| P1-S02 | Second. |

### Phase 2: Next

| P2-S01 to P2-S03 | Range. |
| P2-S04 | Single. |
"""


class TestGateScripts(IntegrationTestCase):
	def test_p1_s14_gate_fails_when_a_scenario_id_has_no_test(self):
		"""P1-S14: the gate script fails when a scenario ID has no test."""
		gate = load_script("phase_gate")
		ids = gate.scenario_ids(SPEC_SAMPLE, 2)
		self.assertEqual(ids, ["P1-S01", "P1-S02", "P2-S01", "P2-S02", "P2-S03", "P2-S04"])
		tests = textwrap.dedent(
			'''
			class TestX:
				def test_p1_s01_thing(self):
					"""P1-S02: covered in the docstring too."""
				def test_other(self):
					"""Covers P2-S01 to P2-S03 as a range."""
			'''
		)
		covered = gate.covered_ids_in_source(tests)
		missing = gate.missing_scenarios(ids, covered)
		self.assertEqual(missing, ["P2-S04"])
		self.assertEqual(gate.missing_scenarios(ids, covered | {"P2-S04"}), [])

	def test_p1_s14_audit_fails_when_a_throw_has_no_title(self):
		"""P1-S14: the audit fails when a frappe.throw has no title."""
		audit = load_script("audit_conventions")
		bad = textwrap.dedent(
			"""
			import frappe
			def f():
				frappe.throw(frappe._("No title here."))
			def g():
				frappe.throw(frappe._("Has a title."), title=frappe._("Title"))
			"""
		)
		findings = audit.audit_source(bad, "sample.py")
		self.assertEqual(len([f for f in findings if "frappe.throw" in f.message]), 1)
		self.assertEqual(findings[0].line, 4)

	def test_p1_s14_audit_checks_enqueue_and_whitelist(self):
		"""P1-S14: the audit flags an enqueue without job_id and a whitelisted method without methods or type hints."""
		audit = load_script("audit_conventions")
		bad = textwrap.dedent(
			"""
			import frappe
			def a():
				frappe.enqueue("x.y", job_id="1")
			@frappe.whitelist()
			def b(name):
				pass
			@frappe.whitelist(methods=["POST"])
			def c(name: str, count: int = 0):
				frappe.enqueue("x.y", job_id="1", deduplicate=True, enqueue_after_commit=True)
			"""
		)
		messages = [f.message for f in audit.audit_source(bad, "sample.py")]
		self.assertTrue(any("enqueue" in m and "enqueue_after_commit" in m for m in messages))
		self.assertTrue(any("methods=" in m for m in messages))
		self.assertTrue(any("type hint" in m for m in messages))
		self.assertEqual(len(messages), 3)
