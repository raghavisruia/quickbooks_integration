"""The readiness check (SPEC 7.5 step 2, P2-S05).

Each item names one thing the user must do by hand or accept. The check reads the QBO
lists through the client and the current site, and stores the result on the connection.
"""

import json

import frappe
from frappe import _
from frappe.utils import flt

from quickbooks_integration.api.query import query_all
from quickbooks_integration.setup.profile import enabled_features

PARTY_TYPES = (("Customer", "Customer"), ("Vendor", "Supplier"), ("Employee", "Employee"))
NAME_FIELDS = {"Customer": "customer_name", "Supplier": "supplier_name", "Employee": "employee_name"}


CHECK_FAILED = "check_failed"


def readiness_job(connection_name: str, user: str | None = None) -> None:
	"""Worker: read the QuickBooks lists, then store the report. A failure stores one item.

	The reads can take minutes. MariaDB here refuses an update to a row that changed after the
	transaction snapshot (error 1020), so the job commits after the reads and writes the report
	from a new snapshot. A worker may commit. SPEC 4.3 rule 4 covers lifecycle code only.
	"""
	from quickbooks_integration.api.client import QuickBooksClient

	try:
		client = QuickBooksClient(connection_name)
		data = read_lists(client)
		data["stock_shortages"] = read_shortages(
			frappe.get_doc("QuickBooks Connection", connection_name), client
		)
		data["sample"] = read_doc_sample(client)
		frappe.db.commit()  # End the read snapshot. See the docstring.
		store_report(frappe.get_doc("QuickBooks Connection", connection_name), data)
	except Exception:
		frappe.db.rollback()
		record_failure(connection_name)
	from quickbooks_integration.setup.migration import READINESS_FLAG, publish_progress

	# The page reads the report only after it is committed (Phase 11).
	def done():
		frappe.cache.delete_value(READINESS_FLAG.format(connection_name))
		publish_progress(connection_name, "migrate", user)

	frappe.db.after_commit.add(done)


def record_failure(connection_name: str) -> None:
	"""Store one item that says the check failed, so the page stops waiting and Accept refuses."""
	frappe.log_error(
		title="QuickBooks readiness check failed",
		reference_doctype="QuickBooks Connection",
		reference_name=connection_name,
	)
	failed = item(
		CHECK_FAILED,
		"action",
		_("The check of your data failed"),
		_("The check could not read QuickBooks. See the Error Log, then run the check again."),
	)
	frappe.db.set_value("QuickBooks Connection", connection_name, "readiness_report", json.dumps([failed]))


def read_lists(client) -> dict:
	"""The lists that the check needs, in one batch request (P10-S01)."""
	from quickbooks_integration.api.batch import read_lists

	# Account: the Bad Debt accounts (Step 5.9).
	return read_lists(client, ("Customer", "Vendor", "Employee", "Item", "Account"))


def run_readiness_check(connection, client) -> list[dict]:
	data = read_lists(client)
	data["stock_shortages"] = read_shortages(connection, client)
	data["sample"] = read_doc_sample(client)
	return store_report(connection, data)


def read_doc_sample(client) -> list[dict] | None:
	"""The sample of documents for the price decimals (OI-9) and the negative lines (OI-10), read
	once. None when the read fails: the check still ends, and the move checks each document."""
	from quickbooks_integration.setup.rate_precision import read_sample

	try:
		return read_sample(client)
	except Exception:
		frappe.log_error(title="QuickBooks sample of documents")
		return None


def read_shortages(connection, client) -> list[dict] | None:
	"""The stock pre-check (Part 3, section 9), only when the move copies history and QBO tracks
	stock. None when it could not run: the report then says so."""
	from frappe.utils import today

	start = connection.history_start_date
	if not start or str(start) == str(connection.cutover_date or ""):
		return []
	if not enabled_features(connection).get("inventory"):
		return []
	from quickbooks_integration.setup.stock_precheck import shortages

	try:
		return shortages(client, str(start), today())
	except Exception:
		frappe.log_error(title="QuickBooks stock pre-check")
		return None


CHECKED_KEY = "qbo_readiness_checked:{0}"


def store_report(connection, data: dict) -> list[dict]:
	items = build_readiness(connection, data)
	connection.db_set({"readiness_report": json.dumps(items), "readiness_accepted": 0})
	# The time of the check, for "Checked {time}" on the Move data step (Phase 11).
	frappe.db.set_default(CHECKED_KEY.format(connection.name), str(frappe.utils.now_datetime()))
	return items


def build_readiness(connection, data: dict) -> list[dict]:
	"""Pure: the readiness items for the given QBO lists and the current site."""
	features = enabled_features(connection)
	items = [
		masked_tax_ids(data),
		payroll(features),
		bundles(data),
		stock_tolerance(data),
		book_close_date(features),
		multi_currency(connection, features, data),
	]
	items.append(refused_addresses(data))
	items.extend(name_collisions(data))
	items.extend(stock_shortage_items(data))
	from quickbooks_integration.setup import bad_debt, negative_lines, rate_precision

	sample = data.get("sample")
	found = []
	if sample is not None:
		found = [
			rate_precision.readiness_item(rate_precision.scan(sample, data.get("Item", []))),
			negative_lines.readiness_item(
				negative_lines.scan(sample, data.get("Item", []), bad_debt.bad_ids(data))
			),
		]
	# The ids of the Bad Debt accounts go in the report even with no sample: the move needs them.
	found.append(bad_debt.readiness_item(data, sample))
	items.extend(i for i in found if i)
	return items


STOCK_SHORTAGE = "stock_shortage"


def stock_shortage_items(data: dict) -> list[dict]:
	"""One action row for each item that would go below zero in ERPNext. ERPNext never allows
	negative stock (D5), so the move waits for these (Part 3, section 9)."""
	found = data.get("stock_shortages")
	if found is None:
		return [
			item(
				STOCK_SHORTAGE,
				"action",
				_("Stock check did not run"),
				_(
					"The app could not read the stock history from QuickBooks. Click Check again, or move balances only by setting both dates the same."
				),
				1,
			)
		]
	items_by_name = {i.get("Name"): i for i in data.get("Item", [])}
	rows = []
	for row in found:
		qbo_item = items_by_name.get(row["item"]) or {}
		entry = item(
			STOCK_SHORTAGE,
			"action",
			_("Stock goes below zero: {0}").format(row["item"]),
			_("From {0}, {1} leaves {2} units at the lowest. ERPNext cannot post that.").format(
				row.get("first_date") or row["date"],
				row.get("first_document") or row["document"],
				f"{row['lowest']:g}",
			),
			1,
		)
		# The Fix screen needs the QBO item and a cost to show the value of the fix.
		entry["shortage"] = {
			**row,
			"item_id": qbo_item.get("Id"),
			"cost": flt(qbo_item.get("PurchaseCost")),
		}
		rows.append(entry)
	return rows


def masked_tax_ids(data: dict) -> dict:
	with_ids = [v["DisplayName"] for v in data.get("Vendor", []) if v.get("TaxIdentifier")]
	return item(
		"masked_tax_ids",
		"warning",
		_("Tax IDs are masked"),
		_(
			"QuickBooks hides every tax ID from other apps. {0} suppliers have one. Import them on the last screen, after the move."
		).format(len(with_ids)),
		len(with_ids),
		with_ids,
	)


def refused_addresses(data: dict) -> dict:
	"""The QBO addresses that this site refuses. Their party moves without them (party_links.py)."""
	from quickbooks_integration.mappers.masters.party_links import address_problem

	keys = {"Customer": ("BillAddr", "ShipAddr"), "Vendor": ("BillAddr",), "Employee": ("PrimaryAddr",)}
	names = []
	for entity, fields in keys.items():
		for record in data.get(entity, []):
			for field in fields:
				problem = address_problem(record.get(field) or {})
				if problem:
					names.append(f"{record.get('DisplayName')}: {problem}")
	return item(
		"refused_addresses",
		"warning",
		_("Addresses ERPNext refuses"),
		_(
			"ERPNext cannot read the state or the ZIP of these addresses, or they have none. The customer or supplier moves without the address. Correct them in QuickBooks before the move, or add them in ERPNext after it."
		),
		len(names),
		names,
	)


def payroll(features: dict) -> dict:
	active = features.get("payroll")
	return item(
		"payroll",
		"info",
		_("Payroll is not included"),
		_("Payroll is active in QuickBooks. Payroll data does not move.")
		if active
		else _("Payroll data does not move. QuickBooks payroll is not active for this company."),
		1 if active else 0,
	)


def bundles(data: dict) -> dict:
	names = [i["Name"] for i in data.get("Item", []) if i.get("Type") == "Group"]
	return item(
		"bundles",
		"info",
		_("Bundles are one-way"),
		_("1 bundle becomes a Product Bundle. A change in ERPNext does not go back to QuickBooks.")
		if len(names) == 1
		else _(
			"{0} bundles become Product Bundles. A change in ERPNext does not go back to QuickBooks."
		).format(len(names)),
		len(names),
		names,
	)


def stock_tolerance(data: dict) -> dict:
	"""The tolerance is a setting, not an error. Items that track quantity make it a warning."""
	tracked = [i["Name"] for i in data.get("Item", []) if i.get("TrackQtyOnHand")]
	return item(
		"stock_tolerance",
		"warning" if tracked else "info",
		_("Stock value tolerance"),
		_(
			"{0} items track quantity. QuickBooks reports a rounded stock value, so set Stock value tolerance under More options on the Map taxes step."
		).format(len(tracked)),
		len(tracked),
		tracked,
	)


def book_close_date(features: dict) -> dict:
	date = features.get("book_close_date")
	return item(
		"book_close_date",
		"warning" if date else "info",
		_("Book close date"),
		_("QuickBooks books are closed through {0}. A write before that date goes to review.").format(date)
		if date
		else _("QuickBooks has no book close date."),
		1 if date else 0,
	)


def multi_currency(connection, features: dict, data: dict) -> dict:
	currencies = {
		(c.get("CurrencyRef") or {}).get("value") for c in data.get("Customer", []) + data.get("Vendor", [])
	}
	currencies.discard(None)
	foreign = sorted(c for c in currencies if c != connection.home_currency)
	return item(
		"multi_currency",
		"warning" if foreign else "info",
		_("Multi-currency"),
		_("Multi-currency is on. Parties use {0} besides {1}.").format(
			", ".join(foreign) or _("no other currency"), connection.home_currency
		)
		if features.get("multi_currency")
		else _("Multi-currency is off. Every party uses {0}.").format(connection.home_currency),
		len(foreign),
		foreign,
	)


def name_collisions(data: dict) -> list[dict]:
	"""A QBO party name that exists in ERPNext as a different party type, or two QBO types with one name.

	MariaDB compares names without case and trailing spaces, so the check keys each name
	the same way: stripped and case-folded. The first QBO spelling is the display name.
	"""
	by_key: dict[str, set] = {}
	display: dict[str, str] = {}
	for entity, doctype in PARTY_TYPES:
		for record in data.get(entity, []):
			name = (record.get("DisplayName") or "").strip()
			if name:
				display.setdefault(_key(name), name)
				by_key.setdefault(_key(name), set()).add(doctype)
	names = list(display.values())
	for _entity, doctype in PARTY_TYPES:
		if not names:
			break
		for name in frappe.get_all(
			doctype, filters={NAME_FIELDS[doctype]: ("in", names)}, pluck=NAME_FIELDS[doctype]
		):
			if _key(name) in by_key:
				by_key[_key(name)].add(f"ERPNext {doctype}")
	return [
		collision_item(display[key], kinds) for key, kinds in sorted(by_key.items()) if is_collision(kinds)
	]


def _key(name: str) -> str:
	return name.strip().casefold()


def is_collision(kinds: set) -> bool:
	qbo_kinds = {k for k in kinds if not k.startswith("ERPNext")}
	erp_kinds = {k.removeprefix("ERPNext ") for k in kinds if k.startswith("ERPNext")}
	return len(qbo_kinds) > 1 or bool(erp_kinds and erp_kinds != qbo_kinds)


def kind_label(kind: str) -> str:
	"""A translated label: "Customer in QuickBooks" or "Supplier in ERPNext"."""
	if kind.startswith("ERPNext "):
		return _("{0} in ERPNext").format(_(kind.removeprefix("ERPNext ")))
	return _("{0} in QuickBooks").format(_(kind))


def collision_item(name: str, kinds: set) -> dict:
	return item(
		"name_collision",
		"action",
		_("Name collision: {0}").format(name),
		_("{0} exists as {1}. Rename one of them in QuickBooks or in ERPNext.").format(
			name, ", ".join(sorted(kind_label(k) for k in kinds))
		),
		1,
		[name],
	)


def item(key: str, severity: str, title: str, detail: str, count: int = 0, names: list | None = None) -> dict:
	return {
		"key": key,
		"severity": severity,
		"title": title,
		"detail": detail,
		"count": count,
		"names": (names or [])[:50],
	}
