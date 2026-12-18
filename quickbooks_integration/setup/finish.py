"""The sync choice, the finish of the setup, the company list, and the copy to production.

The Company step stores where the team works after the move (sync_after_move) and how fast changes
arrive (sync_speed). Sync can start only when the books match (D2), so the choice waits on the
connection. The Finish button of Move data sets the mode from it, enables the selected Auto Repeat
records (D29), and marks the setup complete. There is no Go live step.
"""

import frappe
from frappe import _
from frappe.utils import cint, now_datetime

from quickbooks_integration.integrations import taxjar
from quickbooks_integration.setup.final_move import enable, final_state

# The direction cards of the Company step, and the mode each one sets.
DIRECTIONS = {"qb": "One-way Sync", "both": "Two-way Sync", "none": "Migrate"}
SYNC_MODES = ("One-way Sync", "Two-way Sync")
SPEEDS = ("Every 15 minutes", "Instantly")
# The poll interval of each speed. With webhooks the poll stays, as a backup.
# The poll interval when webhooks do not bring the changes. While they work, the poll is a safety
# net every 6 hours (engine/sync_health.py, 14 Dec 2026).
POLL_MINUTES = {"Every 15 minutes": 15, "Instantly": 15}
RULE_FIELDS = ("conflict_rule", "edit_rule")
ATTACHMENT_FIELDS = ("attachments_enabled", "attachment_size_limit_mb")
TAXJAR_FIELDS = ("taxjar_keep_qbo_tax", "taxjar_file_inbound")
# The settings that "Set up production" copies from a test connection. Keys, tokens, the company,
# the dates, and the record maps stay empty: production starts fresh.
COPY_FIELDS = (
	"sync_after_move",
	"sync_speed",
	"poll_interval_minutes",
	*RULE_FIELDS,
	*ATTACHMENT_FIELDS,
	*TAXJAR_FIELDS,
	"class_target",
	"location_target",
	"default_item_group",
	"default_customer_group",
	"default_supplier_group",
	"stock_value_tolerance",
)


def mode_labels() -> dict:
	return {
		"Not Started": _("Not started"),
		"Migrate": _("Not syncing"),
		"One-way Sync": _("Syncing from QuickBooks"),
		"Two-way Sync": _("Syncing both ways"),
	}


def sync_options(connection) -> dict:
	"""The choices of the rules under "More options" of the Company step."""
	meta = frappe.get_meta(connection.doctype)
	return {field: (meta.get_field(field).options or "").split("\n") for field in RULE_FIELDS}


def save_sync(
	connection, direction, speed=None, rules: dict | None = None, webhook_verifier_token=None
) -> None:
	"""The sync choice of the Company step. The screen has no choice of speed (owner decision of
	14 Dec 2026): with the webhook verifier token the sync is instant, and without it ERPNext checks
	QuickBooks every 15 minutes. `speed` is kept for old callers and is not read."""
	if direction not in DIRECTIONS:
		frappe.throw(_("Select where your team works after the move."), title=_("Sync Choice Missing"))
	connection.sync_after_move = DIRECTIONS[direction]
	new_token = (webhook_verifier_token or "").strip()
	if new_token:
		connection.webhook_verifier_token = new_token
	if connection.sync_after_move in SYNC_MODES:
		apply_speed(connection)
	for field, value in (rules or {}).items():
		if field in RULE_FIELDS and value:
			connection.set(field, value)
	if cint(connection.setup_complete):
		# After the setup, the choice is the mode at once: "No sync" stops the sync. A sync mode
		# starts only when the books match, as on the Finish button (D2).
		connection.mode = connection.sync_after_move if sync_allowed(connection) else "Migrate"
		# The app sets the mode, so a move to Two-way Sync keeps its new start time.
		connection.flags.qbo_step = True


def apply_speed(connection) -> None:
	"""The speed follows the webhook verifier token (owner decision of 14 Dec 2026): with it,
	QuickBooks calls ERPNext at each change and a check every 5 minutes is the backup; without it,
	ERPNext checks QuickBooks every 15 minutes. A token set on the row and not saved yet counts."""
	token = connection.get("webhook_verifier_token")
	if token and set(str(token)) == {"*"}:
		# The masked value of a stored password: read the stored one.
		token = None
	has_token = bool(token) or bool(
		not connection.is_new() and connection.get_password("webhook_verifier_token", raise_exception=False)
	)
	speed = "Instantly" if has_token else "Every 15 minutes"
	connection.sync_speed = speed
	connection.poll_interval_minutes = POLL_MINUTES[speed]


def sync_allowed(connection) -> bool:
	return connection.sync_after_move in SYNC_MODES and bool(cint(connection.reconciled))


def direction_of(connection) -> str:
	return {mode: key for key, mode in DIRECTIONS.items()}.get(connection.sync_after_move, "qb")


# ------------------------------------------------------------ finish (the last button of Move data)


def finish_state(connection) -> dict:
	"""What the Finish button does: the mode it sets, and the recurring documents that wait."""
	will_sync = sync_allowed(connection)
	differs = latest_differences(connection.name)
	return {
		"sync_after_move": connection.sync_after_move,
		"will_sync": will_sync,
		"reconciled": bool(cint(connection.reconciled)),
		# The user may accept what still differs and start the sync (mock cycle, X31).
		"differs": differs,
		"can_accept": can_accept(connection, differs),
		"auto_repeats": [row for row in final_state(connection)["auto_repeats"] if row.disabled],
	}


def latest_differences(connection_name: str) -> int | None:
	"""The rows that differ in the latest books check, or None with no check yet."""
	from quickbooks_integration.quickbooks_integration.page.quickbooks_books_check.quickbooks_books_check import (
		run_list,
	)

	runs = run_list(connection_name)
	return runs[0]["differs"] if runs else None


def can_accept(connection, differs: int | None) -> bool:
	"""The books were checked after a finished move, rows still differ, and the user chose a sync."""
	return bool(
		cint(connection.migration_complete)
		and not cint(connection.reconciled)
		and connection.sync_after_move in SYNC_MODES
		and differs
	)


def accept_differences(connection) -> dict:
	"""Start the sync with the rows that still differ (mock cycle, X31). D2 holds the sync until the
	books match; a user who can change the connection may accept the differences instead. The
	connection keeps a comment with what was accepted, by whom, and when."""
	differs = latest_differences(connection.name)
	if not can_accept(connection, differs):
		frappe.throw(
			_("Nothing waits for an accept: check the books first, or the sync is already on."),
			title=_("Nothing to Accept"),
		)
	connection.add_comment(
		"Info",
		_("{0} accepted {1} rows that differ in the books check and started the sync.").format(
			frappe.session.user, differs
		),
	)
	connection.db_set("reconciled", 1)
	connection.reload()
	return finish_setup(connection, [])


def finish_setup(connection, auto_repeats: list | None) -> dict:
	"""Set the mode, enable the selected Auto Repeat records, and mark the setup complete. Sync
	starts only when the books match (D2); otherwise the mode is Migrate and the page says why."""
	if not cint(connection.migration_complete):
		frappe.throw(
			_("The migration is not complete, so wait until it ends."),
			title=_("Migration Not Complete"),
		)
	state = finish_state(connection)
	connection.mode = connection.sync_after_move if state["will_sync"] else "Migrate"
	# A plain save keeps the stored sync state (the cursor of a poll that runs now). The flag of a
	# finished setup is sync state too, so it is written after the save (round 1 of phase 11).
	connection.save()
	connection.db_set({"setup_complete": 1, "live_since": now_datetime()})
	enabled = enable(connection, list(auto_repeats or []))["enabled"] if auto_repeats else 0
	return {"mode": connection.mode, "enabled": enabled, "setup_complete": 1}


# ------------------------------------------------------------ the company list


def summary(connection) -> dict:
	"""The facts of one company on the list: its name, its sync, its state, and its counts."""
	from quickbooks_integration.setup.books_result import books_result
	from quickbooks_integration.setup.migration import review_count

	result = books_result(connection)
	return {
		# The committed state of the access, as the Connect step reads it: a refused token shows
		# "Reconnect needed" on the list, not "Connected".
		"status": connection.token_store().read().get("status") or connection.status,
		"environment": connection.environment,
		"qbo_company": connection.qbo_company_name,
		"currency": connection.home_currency,
		"mode": connection.mode,
		"direction": direction_of(connection) if connection.mode in SYNC_MODES else "none",
		"sync": mode_labels().get(connection.mode, connection.mode),
		"paused": bool(cint(connection.paused)),
		"last_poll": connection.last_successful_poll,
		"company": connection.company,
		"start_date": connection.cutover_date,
		"books_match": result["match"] if result else None,
		"review_count": review_count(connection.name),
		"failed_count": frappe.db.count(
			"QuickBooks Record Map", {"connection": connection.name, "status": "Failed"}
		),
		"started_on": connection.creation,
		"live_since": connection.live_since,
	}


# The review items of a live company, one row for each cause, in the order of the Errors page.
ISSUE_ORDER = (
	"Tax Not Mapped",
	"Missing Mapping",
	"Edit Held",
	"Conflict",
	"Total Mismatch",
	"Closed Period",
	"Unsupported Structure",
	"Region Limit",
)


def issue_text(category: str, count: int) -> str:
	"""The row of one cause, for one record or for more."""
	one = count == 1
	texts = {
		"Tax Not Mapped": _("1 record uses a tax code with no mapping")
		if one
		else _("{0} records use a tax code with no mapping"),
		"Missing Mapping": _("1 record uses an account with no mapping")
		if one
		else _("{0} records use an account with no mapping"),
		"Edit Held": _("1 record changed after posting") if one else _("{0} records changed after posting"),
		"Conflict": _("1 record changed on both sides") if one else _("{0} records changed on both sides"),
		"Total Mismatch": _("1 record has a different total")
		if one
		else _("{0} records have a different total"),
		"Closed Period": _("1 record is in a closed period")
		if one
		else _("{0} records are in a closed period"),
		"Unsupported Structure": _("1 record cannot be copied as is")
		if one
		else _("{0} records cannot be copied as is"),
		"Region Limit": _("1 record is not supported in this country")
		if one
		else _("{0} records are not supported in this country"),
	}
	other = _("1 other record to review") if one else _("{0} other records to review")
	return texts.get(category, other).format(count)


def issues_of(connection, card: dict) -> list[dict]:
	"""What the user must look at on a live company: the books, the failed records, and the review
	items by cause. Each row has its count, its text, and the action that opens its fix."""
	rows = []
	if card["books_match"] is False:
		rows.append({"count": 1, "text": _("The books do not match"), "action": "check"})
	failed = card["failed_count"]
	if failed:
		text = _("1 record failed to sync") if failed == 1 else _("{0} records failed to sync").format(failed)
		rows.append({"count": failed, "text": text, "action": "failed"})
	counts = dict(
		frappe.get_all(
			"QuickBooks Review Item",
			filters={"connection": connection.name, "status": "Open"},
			fields=["category", {"COUNT": "*", "as": "count"}],
			group_by="category",
			as_list=True,
		)
	)
	for category in ISSUE_ORDER:
		count = counts.pop(category, 0)
		if count:
			action = "map" if category == "Tax Not Mapped" else "review"
			rows.append(
				{"count": count, "text": issue_text(category, count), "action": action, "category": category}
			)
	# A cause with no text of its own still shows, so the count on the card is complete.
	other = sum(counts.values())
	if other:
		rows.append({"count": other, "text": issue_text(None, other), "action": "review"})
	return rows


def stats_of(connection) -> list[dict]:
	"""The counts of a live company: the documents that synced, and the accounts. "Live since"
	shows only when the date is known."""
	synced = dict(
		frappe.get_all(
			"QuickBooks Record Map",
			filters={
				"connection": connection.name,
				"status": "Synced",
				"qbo_entity": ("in", ("Invoice", "Bill")),
			},
			fields=["qbo_entity", {"COUNT": "*", "as": "count"}],
			group_by="qbo_entity",
			as_list=True,
		)
	)
	stats = [
		{"label": _("Invoices"), "value": synced.get("Invoice", 0), "type": "count"},
		{"label": _("Bills"), "value": synced.get("Bill", 0), "type": "count"},
	]
	accounts = frappe.get_all(
		"QuickBooks Record Map",
		filters={"connection": connection.name, "qbo_entity": "Account", "status": ("!=", "Excluded")},
		fields=["status"],
		pluck="status",
	)
	stats.append(
		{
			"label": _("Accounts mapped"),
			"value": _("{0} of {1}").format(sum(1 for s in accounts if s == "Synced"), len(accounts)),
			"type": "text",
		}
	)
	if connection.live_since:
		stats.append({"label": _("Live since"), "value": connection.live_since, "type": "date"})
	return stats


def company_cards(connections: list[dict]) -> list[dict]:
	"""One card for each connection the user can read, finished or not."""
	from quickbooks_integration.setup.step_list import STEPS, step_list
	from quickbooks_integration.setup.wizard import first_incomplete_step, step_status

	labels = {step["key"]: step["label"] for step in step_list()}
	cards = []
	for row in connections:
		connection = frappe.get_doc("QuickBooks Connection", row["name"])
		card = {
			"name": connection.name,
			"setup_complete": bool(cint(connection.setup_complete)),
			**summary(connection),
		}
		if card["setup_complete"]:
			card["issues"] = issues_of(connection, card)
			card["stats"] = stats_of(connection)
		else:
			step = first_incomplete_step(step_status(connection))
			card["next_step"] = labels[step]
			card["next_key"] = step
			card["progress"] = round(STEPS.index(step) / len(STEPS) * 100)
		cards.append(card)
	return cards


# ------------------------------------------------------------ set up production


def copy_to_production(source, company_name: str | None) -> dict:
	"""A new Production connection with the settings of a test connection. The tax mapping follows
	when the tax codes of the production company load (copy_tax_maps)."""
	if source.environment != "Sandbox":
		frappe.throw(_("Only a test company can be copied to production."), title=_("Not a Test Company"))
	doc = frappe.new_doc("QuickBooks Connection")
	doc.environment = "Production"
	doc.company = ""
	for field in COPY_FIELDS:
		doc.set(field, source.get(field))
	if doc.sync_speed == "Instantly":
		# The token belongs to the Intuit app of the test company: production enters its own.
		doc.sync_speed = SPEEDS[0]
		doc.poll_interval_minutes = POLL_MINUTES[SPEEDS[0]]
	doc.new_company_name = (company_name or "").strip() or None
	doc.copied_from = source.name
	doc.insert()
	return {"connection": doc.name}


def copy_tax_maps(connection) -> int:
	"""After the tax codes of a copied connection load: each code that still needs a mapping takes
	the choice of the test code with the same name. A template of another company does not fit, so
	only "Do not map", and templates of this connection's company, are copied."""
	if not connection.copied_from:
		return 0
	source = {
		row.qbo_tax_code_name: row
		for row in frappe.get_all(
			"QuickBooks Tax Map",
			filters={"connection": connection.copied_from, "status": ("in", ("Mapped", "Ignored"))},
			fields=[
				"qbo_tax_code_name",
				"status",
				"sales_template",
				"purchase_template",
				"item_tax_template",
			],
		)
	}
	templates = ("sales_template", "purchase_template", "item_tax_template")
	copied = 0
	for name in frappe.get_all(
		"QuickBooks Tax Map", filters={"connection": connection.name, "status": "Needs Mapping"}, pluck="name"
	):
		doc = frappe.get_doc("QuickBooks Tax Map", name)
		match = source.get(doc.qbo_tax_code_name)
		if not match:
			continue
		if match.status == "Ignored":
			doc.status = "Ignored"
		else:
			for field in templates:
				value = match.get(field)
				if value and same_company(field, value, connection.company):
					doc.set(field, value)
			if not doc.templates_complete():
				continue
			doc.status = "Mapped"
		doc.save()
		copied += 1
	return copied


def same_company(field: str, template: str, company: str | None) -> bool:
	doctype = {
		"sales_template": "Sales Taxes and Charges Template",
		"purchase_template": "Purchase Taxes and Charges Template",
		"item_tax_template": "Item Tax Template",
	}[field]
	return bool(company) and frappe.db.get_value(doctype, template, "company") == company


def taxjar_values(connection) -> dict:
	return {field: connection.get(field) for field in TAXJAR_FIELDS} if taxjar.installed() else {}
