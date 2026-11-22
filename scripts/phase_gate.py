#!/usr/bin/env python3
"""Phase gate for quickbooks_migrate_sync (SPEC section 12).

Usage:
  python apps/quickbooks_migrate_sync/scripts/phase_gate.py <N> [--skip-live] [--save]

Steps, in sequence: migrate, tests, scenario IDs, ruff, semgrep on changed files,
convention audit, reconciliation (from phase 4), live check for each region with a token.
Exit 0 and print "PHASE <N> GATE: PASS" only when every step passes.
"""

import ast
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

SCRIPTS_DIR = os.path.abspath(os.path.dirname(__file__))
APP_ROOT = os.path.abspath(os.path.join(SCRIPTS_DIR, ".."))
BENCH_ROOT = os.path.abspath(os.path.join(APP_ROOT, "..", ".."))
APP = "quickbooks_migrate_sync"
SITE = "quickbooks.localhost"
TAXJAR_SITE = "quickbooks-taxjar.localhost"
SEMGREP_RULES = "/tmp/frappe-semgrep-rules"
REGIONS = ("US", "GB", "CA", "AU")
TAXJAR_TEST_MODULE = "quickbooks_migrate_sync.tests.test_taxjar"

SCENARIO = re.compile(r"\bP(\d+)-S(\d{2})\b(?:\s+to\s+P\1-S(\d{2})\b)?")


class Gate:
	def __init__(self, phase: int, skip_live: bool = False):
		self.phase = phase
		self.skip_live = skip_live
		self.failures: list[str] = []
		self.blocked: list[str] = []
		self.lines: list[str] = []

	# ------------------------------------------------------------ output

	def say(self, text: str) -> None:
		print(text, flush=True)
		self.lines.append(text)

	def step(self, name: str, ok: bool, detail: str = "") -> None:
		status = "PASS" if ok else "FAIL"
		self.say(f"[{status}] {name}" + (f": {detail}" if detail else ""))
		if not ok:
			self.failures.append(name)

	# ------------------------------------------------------------ steps

	def run(self) -> bool:
		self.say(f"Phase gate for phase {self.phase}")
		migrated = self.step_migrate()
		if migrated:
			self.step_tests()
		self.step_scenarios()
		self.step_ruff()
		self.step_semgrep()
		self.step_audit()
		self.step_reconciliation()
		self.step_live()
		for item in self.blocked:
			self.say(f"[BLOCKED] {item}")
		ok = not self.failures
		self.say(f"PHASE {self.phase} GATE: {'PASS' if ok else 'FAIL'}")
		if self.blocked and ok:
			self.say("Result: PASS with blocked scenarios")
		return ok

	def step_migrate(self) -> bool:
		result = bench(SITE, "migrate")
		ok = result.returncode == 0 and "Traceback" not in result.output
		self.step("1 migrate", ok, tail(result.output) if not ok else "")
		return ok

	def step_tests(self) -> None:
		report = os.path.join(BENCH_ROOT, "sites", f".phase-gate-{APP}.xml")
		result = bench(SITE, "run-tests", "--app", APP, "--junit-xml-output", report)
		ok, detail = self._read_junit(report, result)
		self.step("2 tests", ok, detail)
		if self.phase >= 7:
			report2 = os.path.join(BENCH_ROOT, "sites", f".phase-gate-{APP}-taxjar.xml")
			result2 = bench(
				TAXJAR_SITE, "run-tests", "--module", TAXJAR_TEST_MODULE, "--junit-xml-output", report2
			)
			ok2, detail2 = self._read_junit(report2, result2)
			self.step("2b TaxJar site tests", ok2, detail2)

	def _read_junit(self, report: str, result) -> tuple[bool, str]:
		if not os.path.exists(report):
			return False, "no junit report: " + tail(result.output)
		roots = parse_junit_documents(report)
		if not roots:
			return False, "empty junit report: " + tail(result.output)
		suites = [
			s for root in roots for s in ([root] if root.tag == "testsuite" else list(root.iter("testsuite")))
		]
		tests = sum(int(s.get("tests", 0)) for s in suites)
		failures = sum(int(s.get("failures", 0)) for s in suites)
		errors = sum(int(s.get("errors", 0)) for s in suites)
		for skipped in (el for root in roots for el in root.iter("skipped")):
			message = skipped.get("message") or ""
			match = re.search(r"BLOCKED: no sandbox token for (\w+)", message)
			if match:
				self.blocked.append(f"test skipped, {match.group(0)}")
		ok = result.returncode == 0 and failures == 0 and errors == 0 and tests > 0
		return ok, f"{tests} tests, {failures} failures, {errors} errors"

	def step_scenarios(self) -> None:
		ids = scenario_ids(Path(APP_ROOT, "SPEC.md").read_text(), self.phase)
		covered = set()
		for path in test_files(os.path.join(APP_ROOT, APP)):
			covered |= covered_ids_in_source(Path(path).read_text())
		missing = missing_scenarios(ids, covered)
		self.step(
			"3 scenario IDs",
			not missing,
			f"{len(ids)} IDs" + (", missing: " + ", ".join(missing) if missing else ""),
		)

	def step_ruff(self) -> None:
		check = run([*ruff_command(), "check", APP_ROOT], cwd=BENCH_ROOT)
		fmt = run([*ruff_command(), "format", "--check", APP_ROOT], cwd=BENCH_ROOT)
		ok = check.returncode == 0 and fmt.returncode == 0
		self.step("4 ruff", ok, "" if ok else tail(check.output + fmt.output))

	def step_semgrep(self) -> None:
		files = changed_python_files(self.phase)
		if not files:
			self.step("5 semgrep", True, "no changed Python files")
			return
		if not os.path.isdir(SEMGREP_RULES):
			run(
				[
					"git",
					"clone",
					"-q",
					"--depth",
					"1",
					"https://github.com/frappe/semgrep-rules.git",
					SEMGREP_RULES,
				]
			)
		result = run(
			["uvx", "semgrep", "scan", "--quiet", "--config", f"{SEMGREP_RULES}/rules", "--json", *files],
			cwd=APP_ROOT,
		)
		try:
			findings = json.loads(result.stdout).get("results", [])
		except json.JSONDecodeError:
			self.step("5 semgrep", False, "semgrep did not return JSON: " + tail(result.output))
			return
		detail = f"{len(files)} files, {len(findings)} findings"
		for finding in findings[:20]:
			detail += f"\n    {finding['path']}:{finding['start']['line']} {finding['check_id']}"
		self.step("5 semgrep", not findings, detail)

	def step_audit(self) -> None:
		result = run([bench_python(), os.path.join(SCRIPTS_DIR, "audit_conventions.py")], cwd=BENCH_ROOT)
		self.step("6 audit conventions", result.returncode == 0, tail(result.output))

	def step_reconciliation(self) -> None:
		if self.phase < 4:
			self.step("7 reconciliation", True, "not required before phase 4")
			return
		regions = ["US"] if self.phase < 8 else list(REGIONS)
		result = bench(
			SITE, "execute", f"{APP}.reconcile.gate.run", "--kwargs", json.dumps({"regions": regions})
		)
		ok = result.returncode == 0 and "PASS" in result.output
		self.step("7 reconciliation", ok, tail(result.output))

	def step_live(self) -> None:
		if self.skip_live:
			self.step("8 live check", True, "skipped by flag")
			return
		tokens = site_config().get("qbo_sandbox_refresh_tokens") or {}
		for region in REGIONS:
			if not tokens.get(region):
				self.blocked.append(f"live check, BLOCKED: no sandbox token for {region}")
				continue
			result = bench(
				SITE,
				"execute",
				f"{APP}.tests.live.run",
				"--kwargs",
				json.dumps({"region": region, "phase": self.phase}),
			)
			refused = re.search(r"BLOCKED: sandbox token refused for (\w+)", result.output)
			if result.returncode == 0 and refused:
				# SPEC 14.3: a refused token blocks the region, as a missing one does.
				self.blocked.append(f"live check, {refused.group(0)}")
				continue
			self.step(
				f"8 live check {region}",
				result.returncode == 0,
				"" if result.returncode == 0 else tail(result.output),
			)


def parse_junit_documents(path: str) -> list:
	"""The runner writes one XML document for each test category into one file."""
	text = Path(path).read_text()
	documents = [part for part in re.split(r"(?=<\?xml )", text) if part.strip()]
	return [ET.fromstring(part) for part in documents]


# ---------------------------------------------------------------- scenario helpers


def scenario_ids(spec_text: str, up_to_phase: int) -> list[str]:
	"""Every scenario ID of phases 1 to N in the spec, with ranges expanded."""
	ids = set()
	for match in SCENARIO.finditer(spec_text):
		phase = int(match.group(1))
		if phase > up_to_phase:
			continue
		first, last = int(match.group(2)), int(match.group(3) or match.group(2))
		ids.update(f"P{phase}-S{n:02d}" for n in range(first, last + 1))
	return sorted(ids, key=lambda s: (int(s[1 : s.index("-")]), s))


def covered_ids_in_source(source: str) -> set[str]:
	"""Scenario IDs named in test function names or docstrings (SPEC rule 1.5)."""
	covered = set()
	tree = ast.parse(source)
	for node in ast.walk(tree):
		if not (isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name.startswith("test")):
			continue
		texts = [node.name.upper().replace("_", "-"), ast.get_docstring(node) or ""]
		for text in texts:
			for match in SCENARIO.finditer(text):
				first, last = int(match.group(2)), int(match.group(3) or match.group(2))
				covered.update(f"P{match.group(1)}-S{n:02d}" for n in range(first, last + 1))
	return covered


def missing_scenarios(ids: list[str], covered: set[str]) -> list[str]:
	return [i for i in ids if i not in covered]


def test_files(root: str) -> list[str]:
	paths = []
	for folder, dirs, files in os.walk(root):
		dirs[:] = [d for d in dirs if d not in ("node_modules", "public", "__pycache__")]
		paths.extend(os.path.join(folder, f) for f in files if f.startswith("test_") and f.endswith(".py"))
	return sorted(paths)


# ---------------------------------------------------------------- process helpers


class Result:
	def __init__(self, returncode: int, stdout: str, stderr: str):
		self.returncode = returncode
		self.stdout = stdout
		self.stderr = stderr

	@property
	def output(self) -> str:
		return self.stdout + ("\n" + self.stderr if self.stderr else "")


def run(command: list[str], cwd: str | None = None) -> Result:
	completed = subprocess.run(command, cwd=cwd or BENCH_ROOT, capture_output=True, text=True)
	return Result(completed.returncode, completed.stdout, completed.stderr)


def bench(site: str, *args: str) -> Result:
	return run(["bench", "--site", site, *args], cwd=BENCH_ROOT)


def bench_python() -> str:
	return os.path.join(BENCH_ROOT, "env", "bin", "python")


def ruff_command() -> list[str]:
	local = os.path.join(BENCH_ROOT, "env", "bin", "ruff")
	return [local] if os.path.exists(local) else ["uvx", "ruff"]


def site_config() -> dict:
	return json.loads(Path(BENCH_ROOT, "sites", SITE, "site_config.json").read_text())


def phase_base_commit(phase: int) -> str:
	"""The commit where the phase started: the commit of the previous phase, or the root."""
	if phase > 1:
		found = run(
			["git", "log", "-1", "--format=%H", "-i", f"--grep=phase {phase - 1}\\b"], cwd=APP_ROOT
		).stdout.strip()
		if found:
			return found
	return run(["git", "rev-list", "--max-parents=0", "HEAD"], cwd=APP_ROOT).stdout.strip().splitlines()[0]


def changed_python_files(phase: int) -> list[str]:
	base = phase_base_commit(phase)
	diff = run(["git", "diff", "--name-only", "--diff-filter=AM", base, "--", "*.py"], cwd=APP_ROOT).stdout
	untracked = run(["git", "ls-files", "--others", "--exclude-standard", "--", "*.py"], cwd=APP_ROOT).stdout
	files = {line.strip() for line in (diff + untracked).splitlines() if line.strip()}
	return sorted(f for f in files if os.path.exists(os.path.join(APP_ROOT, f)))


def tail(text: str, lines: int = 15) -> str:
	parts = [p for p in text.strip().splitlines() if p.strip()]
	return "\n    " + "\n    ".join(parts[-lines:]) if parts else ""


def main(argv: list[str]) -> int:
	if len(argv) < 2 or not argv[1].isdigit():
		print(__doc__)
		return 2
	phase = int(argv[1])
	gate = Gate(phase, skip_live="--skip-live" in argv)
	ok = gate.run()
	if "--save" in argv:
		path = os.path.join(APP_ROOT, "docs", "phase-reports", f"phase-{phase}-gate.txt")
		os.makedirs(os.path.dirname(path), exist_ok=True)
		Path(path).write_text("\n".join(gate.lines) + "\n")
		print(f"saved {path}")
	return 0 if ok else 1


if __name__ == "__main__":
	sys.exit(main(sys.argv))
