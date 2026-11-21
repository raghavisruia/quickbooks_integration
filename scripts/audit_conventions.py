#!/usr/bin/env python3
"""Audit the code rules of SPEC section 4.3 that a script can check.

Checks:
  1. Each frappe.throw has a title.
  2. Each frappe.enqueue has job_id, deduplicate, and enqueue_after_commit.
  3. Each whitelisted method has methods=[...] and a type hint on each parameter.
  4. No Python file is over 400 lines.
  5. Each dotted path in hooks.py resolves to a Python object.

Run with the bench Python so that hooks resolve:
  env/bin/python apps/quickbooks_migrate_sync/scripts/audit_conventions.py
"""

import ast
import importlib
import importlib.util
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

APP_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PACKAGE_DIR = os.path.join(APP_ROOT, "quickbooks_migrate_sync")
MAX_LINES = 400
SKIP_DIRS = {"node_modules", "public", "__pycache__", ".git"}
HOOK_PATH = re.compile(r"^quickbooks_migrate_sync(\.[A-Za-z_][A-Za-z0-9_]*)+$")
ASSET_SUFFIXES = (".js", ".css", ".json", ".html", ".scss", ".svg", ".png")


@dataclass
class Finding:
	path: str
	line: int
	message: str

	def __str__(self) -> str:
		return f"{self.path}:{self.line}: {self.message}"


def audit_source(code: str, path: str) -> list[Finding]:
	"""Audit one Python source text. Return the findings."""
	findings = []
	line_count = code.count("\n") + (0 if code.endswith("\n") or not code else 1)
	if line_count > MAX_LINES:
		findings.append(Finding(path, 1, f"file has {line_count} lines, the limit is {MAX_LINES}"))
	tree = ast.parse(code, filename=path)
	for node in ast.walk(tree):
		if isinstance(node, ast.Call):
			findings.extend(_audit_call(node, path))
		elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
			findings.extend(_audit_function(node, path))
	return findings


def _audit_call(node: ast.Call, path: str) -> list[Finding]:
	name = _frappe_attr(node.func)
	keywords = {kw.arg for kw in node.keywords if kw.arg}
	if name == "throw" and "title" not in keywords:
		return [Finding(path, node.lineno, "frappe.throw has no title")]
	if name == "enqueue":
		missing = [kw for kw in ("job_id", "deduplicate", "enqueue_after_commit") if kw not in keywords]
		if missing:
			return [Finding(path, node.lineno, "frappe.enqueue is missing " + ", ".join(missing))]
	return []


def _audit_function(node, path: str) -> list[Finding]:
	decorator = _whitelist_decorator(node)
	if decorator is None:
		return []
	findings = []
	keywords = {kw.arg for kw in decorator.keywords} if isinstance(decorator, ast.Call) else set()
	if "methods" not in keywords:
		findings.append(Finding(path, node.lineno, f"whitelisted method {node.name} has no methods= list"))
	params = [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]
	for param in params:
		if param.arg in ("self", "cls"):
			continue
		if param.annotation is None:
			findings.append(
				Finding(path, node.lineno, f"whitelisted method {node.name} has no type hint on {param.arg}")
			)
	return findings


def _whitelist_decorator(node):
	for decorator in node.decorator_list:
		target = decorator.func if isinstance(decorator, ast.Call) else decorator
		if _frappe_attr(target) == "whitelist":
			return decorator
	return None


def _frappe_attr(func) -> str | None:
	if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id == "frappe":
		return func.attr
	return None


def python_files(root: str) -> list[str]:
	paths = []
	for folder, dirs, files in os.walk(root):
		dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
		paths.extend(os.path.join(folder, f) for f in files if f.endswith(".py"))
	return sorted(paths)


def audit_files(root: str) -> list[Finding]:
	findings = []
	for path in python_files(root):
		findings.extend(audit_source(Path(path).read_text(), os.path.relpath(path, APP_ROOT)))
	return findings


def hook_paths(hooks_module) -> list[str]:
	"""Collect every dotted app path from the module variables of hooks.py."""
	found = []

	def walk(value):
		if isinstance(value, str):
			if HOOK_PATH.match(value) and not value.endswith(ASSET_SUFFIXES):
				found.append(value)
		elif isinstance(value, dict):
			for item in value.values():
				walk(item)
		elif isinstance(value, list | tuple | set):
			for item in value:
				walk(item)

	for name, value in vars(hooks_module).items():
		if not name.startswith("_"):
			walk(value)
	return sorted(set(found))


def audit_hooks(hooks_file: str) -> list[Finding]:
	spec = importlib.util.spec_from_file_location("qms_hooks_under_audit", hooks_file)
	module = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(module)
	findings = []
	for dotted in hook_paths(module):
		module_name, _, attr = dotted.rpartition(".")
		try:
			target = importlib.import_module(module_name)
			getattr(target, attr)
		except (ImportError, AttributeError) as e:
			findings.append(Finding("quickbooks_migrate_sync/hooks.py", 1, f"{dotted} does not resolve: {e}"))
	return findings


def main() -> int:
	findings = audit_files(APP_ROOT)
	findings.extend(audit_hooks(os.path.join(PACKAGE_DIR, "hooks.py")))
	for finding in findings:
		print(finding)
	print(f"audit_conventions: {len(findings)} finding(s)")
	return 1 if findings else 0


if __name__ == "__main__":
	sys.exit(main())
