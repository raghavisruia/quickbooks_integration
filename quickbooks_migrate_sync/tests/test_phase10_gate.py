"""Phase 10: the full gate (P10-S08) and the review against the audit groups (P10-S07)."""

import re
from pathlib import Path

from frappe.tests import IntegrationTestCase

from quickbooks_migrate_sync.tests.live import NOT_US, PHASE_SCENARIOS, US_ONLY
from quickbooks_migrate_sync.tests.test_gate import load_script

APP_ROOT = Path(__file__).resolve().parents[2]
GROUPS = (
	"Correctness and stability",
	"Security",
	"Performance",
	"Concurrency",
	"Readability",
	"API design",
	"Testing",
	"Error messages and logging",
)


class TestPhase10Gate(IntegrationTestCase):
	def test_p10_s08_the_phase_10_gate_covers_phases_1_to_10_and_four_regions(self):
		"""P10-S08: the gate of phase 10 checks each scenario ID of phases 1 to 10, reconciles the
		four regions, and runs the live check of each region with each recorder scenario of the
		earlier phases."""
		gate = load_script("phase_gate")
		ids = gate.scenario_ids((APP_ROOT / "SPEC.md").read_text(), 10)
		self.assertEqual({i.split("-")[0] for i in ids}, {f"P{n}" for n in range(1, 11)})
		self.assertEqual(gate.REGIONS, ("US", "GB", "CA", "AU"))
		# Phase 1 reads company_info, which the "company" scenario of the later phases holds too.
		for phase in range(2, 10):
			self.assertLessEqual(set(PHASE_SCENARIOS[phase]), set(PHASE_SCENARIOS[10]), phase)
		for region in gate.REGIONS:
			scenarios = [
				s
				for s in PHASE_SCENARIOS[10]
				if not (s in US_ONLY and region != "US") and not (s in NOT_US and region == "US")
			]
			self.assertIn("history", scenarios, region)

	def test_p10_s07_the_phase_report_lists_each_audit_group_with_no_high_item_open(self):
		"""P10-S07: the phase 10 report lists each group of the review checklist with its result,
		and no item of high severity is open."""
		report = (APP_ROOT / "docs" / "phase-reports" / "phase-10.md").read_text()
		section = report.split("## Security and correctness audit", 1)[1].split("\n## ", 1)[0]
		for group in GROUPS:
			self.assertRegex(section, rf"\| {re.escape(group)} \|", group)
		self.assertIn("Open items of high severity: 0", section)
