"""Phase 10: the user documents (P10-S05) and the README (P10-S06)."""

import re
from pathlib import Path

from frappe.tests import IntegrationTestCase

APP_ROOT = Path(__file__).resolve().parents[2]
CODE = APP_ROOT / "quickbooks_integration"


def wizard_steps() -> tuple:
	"""Phase 13: the steps of the page come from its step list (six steps and a summary)."""
	from quickbooks_integration.setup.step_list import step_list

	return tuple(step["label"] for step in step_list())


CATEGORIES = (
	"Unsupported Structure",
	"Tax Not Mapped",
	"Total Mismatch",
	"Conflict",
	"Edit Held",
	"Closed Period",
	"Missing Mapping",
	"Region Limit",
)


def headings(path: Path) -> set[str]:
	return {line.lstrip("#").strip() for line in path.read_text().splitlines() if line.startswith("#")}


class TestPhase10Docs(IntegrationTestCase):
	def test_p10_s05_the_docs_cover_each_step_mode_category_message_and_limit(self):
		"""P10-S05: docs/ has a getting started page, a section for each wizard step, the three
		modes, a section for each review category, a message list with message, cause, and fix
		(one row for each message title in the code), and the limits of SPEC 5.4 and 6.3."""
		docs = APP_ROOT / "docs"
		self.assertTrue((docs / "getting-started.md").exists())
		self.assertLessEqual(set(wizard_steps()), headings(docs / "setup-wizard.md"))
		self.assertLessEqual({"Migrate", "One-way Sync", "Two-way Sync"}, headings(docs / "modes.md"))
		review = docs / "review.md"
		for category in CATEGORIES:
			self.assertTrue(any(category in h for h in headings(review)), category)
		messages = (docs / "messages.md").read_text()
		self.assertRegex(messages, r"\| *Message *\| *Cause *\| *Fix *\|")
		titles = set()
		for path in CODE.rglob("*.py"):
			if "tests" not in path.parts:
				titles |= set(re.findall(r'frappe\.throw\([\s\S]*?title=_\("([^"]+)"\)', path.read_text()))
		self.assertGreater(len(titles), 50)
		missing = sorted(t for t in titles if t not in messages)
		self.assertEqual(missing, [], "message titles with no row in docs/messages.md")
		limits = headings(docs / "limits.md")
		self.assertIn("QuickBooks Online API limits", limits)
		self.assertIn("What QuickBooks Online cannot represent", limits)

	def test_p10_s06_the_readme_states_the_purpose_install_intuit_setup_and_modes(self):
		"""P10-S06: the README states the purpose, the install steps, the Intuit app setup, and the
		modes."""
		readme = APP_ROOT / "README.md"
		found = headings(readme)
		for section in ("Install", "Set up the Intuit app", "The three modes"):
			self.assertIn(section, found)
		text = readme.read_text()
		self.assertIn("bench get-app", text)
		self.assertIn("com.intuit.quickbooks.accounting", text)
		for mode in ("Migrate", "One-way Sync", "Two-way Sync"):
			self.assertIn(mode, text)
