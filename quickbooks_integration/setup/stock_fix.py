"""Fix on the screen: stock that goes below zero in the copied history (Part 3, section 9).

The pre-check lists each item that goes below zero. From the Review step the user adds the
missing stock in QuickBooks: a quantity adjustment (the default, US only) or a bill from a
supplier, on the first day the item goes below zero. The app writes the documents after the
user confirms, keeps their IDs, and runs the check again. Undo deletes those documents, and only
those, until the move starts.
"""

import hashlib
import json

import frappe
from frappe import _
from frappe.utils import cint, flt, now_datetime

from quickbooks_integration.api.errors import failure_reason

ADJUSTMENT = "adjustment"
BILL = "bill"
ENTITY = {ADJUSTMENT: "InventoryAdjustment", BILL: "Bill"}
STORE_KEY = "qbo_stock_fix:{0}"
NOTE = "Added by ERPNext before the move: stock went below zero on this day."


# ------------------------------------------------------------ state


def stored(connection_name: str) -> dict | None:
	"""The last fix: its kind, the documents it made, and when. None when there is none."""
	value = frappe.db.get_default(STORE_KEY.format(connection_name))
	return json.loads(value) if value else None


def store(connection_name: str, value: dict | None) -> None:
	frappe.db.set_default(STORE_KEY.format(connection_name), json.dumps(value) if value else "")


def refuse_after_start(connection) -> None:
	from quickbooks_integration.setup.migration import started

	if started(connection.name):
		frappe.throw(
			_("The move has started, so change the stock in QuickBooks by hand."),
			title=_("The Move Has Started"),
		)


def can_adjust(connection) -> bool:
	"""QuickBooks keeps quantity adjustments only for US companies (SPEC 5.5)."""
	return (connection.region_module or "") == "US"


# ------------------------------------------------------------ options


def fix_options(connection, client) -> dict:
	"""The choices of the Fix dialog: the accounts for an adjustment and the suppliers for a bill."""
	accounts = rows_of(
		client.query(
			"select * from Account where Active = true and AccountType in "
			"('Cost of Goods Sold', 'Expense', 'Other Expense') maxresults 1000"
		)
	)
	vendors = rows_of(client.query("select * from Vendor where Active = true maxresults 1000"))
	return {
		"can_adjust": can_adjust(connection),
		"default_method": ADJUSTMENT if can_adjust(connection) else BILL,
		"accounts": [{"value": a["Id"], "label": a.get("FullyQualifiedName") or a["Name"]} for a in accounts],
		"default_account": default_account(accounts),
		"vendors": sorted(
			({"value": v["Id"], "label": v["DisplayName"]} for v in vendors), key=lambda v: v["label"].lower()
		),
	}


def default_account(accounts: list[dict]) -> str | None:
	"""Pure: QuickBooks' own Inventory Shrinkage account, else the first cost of goods account."""
	for account in accounts:
		if "shrinkage" in (account.get("Name") or "").lower():
			return account["Id"]
	cogs = [a for a in accounts if a.get("AccountType") == "Cost of Goods Sold"]
	return (cogs or accounts or [{}])[0].get("Id")


def rows_of(response: dict) -> list[dict]:
	body = response.get("QueryResponse") or {}
	return next((v for v in body.values() if isinstance(v, list)), [])


# ------------------------------------------------------------ fix


def clean_rows(rows: list[dict]) -> list[dict]:
	"""Pure: the rows to write. Each needs an item ID, a date, and a quantity above zero."""
	out = []
	for row in rows or []:
		qty = flt(row.get("qty"))
		if not row.get("item_id") or not row.get("date") or qty <= 0:
			frappe.throw(
				_("Each row needs an item, a date, and a quantity above zero."), title=_("Check the Rows")
			)
		out.append(
			{
				"item_id": str(row["item_id"]),
				"item": row.get("item") or "",
				"date": str(row["date"]),
				"qty": qty,
				"cost": flt(row.get("cost")),
			}
		)
	return out


def payload(method: str, row: dict, account: str | None, vendor: str | None) -> dict:
	"""Pure: the QuickBooks document that adds the missing stock for one row."""
	base = {"TxnDate": row["date"], "PrivateNote": NOTE}
	if method == ADJUSTMENT:
		return {
			**base,
			"AdjustAccountRef": {"value": account},
			"Line": [
				{
					"DetailType": "ItemAdjustmentLineDetail",
					"ItemAdjustmentLineDetail": {"ItemRef": {"value": row["item_id"]}, "QtyDiff": row["qty"]},
				}
			],
		}
	return {
		**base,
		"VendorRef": {"value": vendor},
		"Line": [
			{
				"Amount": round(row["qty"] * row["cost"], 2),
				"DetailType": "ItemBasedExpenseLineDetail",
				"ItemBasedExpenseLineDetail": {
					"ItemRef": {"value": row["item_id"]},
					"Qty": row["qty"],
					"UnitPrice": row["cost"],
				},
			}
		],
	}


def fix(connection, client, rows: list[dict], method: str, account: str | None, vendor: str | None) -> dict:
	"""Write one document per row, keep each ID as it is made, then run the check again."""
	refuse_after_start(connection)
	if stored(connection.name):
		frappe.throw(
			_("A fix is in QuickBooks already. Undo it first, or check your data again."),
			title=_("A Fix Exists"),
		)
	method = method if method in ENTITY else ADJUSTMENT
	if method == ADJUSTMENT and not can_adjust(connection):
		frappe.throw(
			_("QuickBooks keeps quantity adjustments only for US companies, so add a bill from a supplier."),
			title=_("Use a Bill"),
		)
	if method == ADJUSTMENT and not account:
		frappe.throw(_("Choose the account for the adjustment."), title=_("Choose an Account"))
	if method == BILL and not vendor:
		frappe.throw(_("Choose the supplier of the bill."), title=_("Choose a Supplier"))
	rows = clean_rows(rows)
	entity = ENTITY[method]
	nonce = frappe.generate_hash(length=8)
	state = {"method": method, "entity": entity, "on": str(now_datetime()), "made": []}
	for row in rows:
		request_id = "fix-" + hashlib.sha1(f"{connection.name}|{nonce}|{row['item_id']}".encode()).hexdigest()[:24]
		try:
			body = client.write(entity, payload(method, row, account, vendor), request_id=request_id)
		except Exception as e:
			# The documents made so far stay known, so Undo can still delete them.
			store(connection.name, state if state["made"] else None)
			frappe.db.commit()
			frappe.throw(
				_("QuickBooks refused the fix for {0}: {1}").format(row["item"], failure_reason(e)),
				title=_("The Fix Stopped"),
			)
		state["made"].append({"id": body[entity]["Id"], "item": row["item"], "date": row["date"], "qty": row["qty"]})
		store(connection.name, state)
	queue_check(connection)
	return {"made": len(state["made"])}


# ------------------------------------------------------------ undo


def undo(connection, client) -> dict:
	"""Delete the documents of the last fix in QuickBooks, then run the check again."""
	refuse_after_start(connection)
	state = stored(connection.name)
	if not state:
		return {"deleted": 0}
	left = list(state["made"])
	deleted = 0
	for doc in list(left):
		try:
			current = client.get(state["entity"], doc["id"])[state["entity"]]
			client.write(
				state["entity"],
				{"Id": current["Id"], "SyncToken": current["SyncToken"]},
				params={"operation": "delete"},
				request_id=f"undo-{connection.name}-{state['entity']}-{doc['id']}",
			)
		except Exception as e:
			store(connection.name, {**state, "made": left})
			frappe.db.commit()
			frappe.throw(
				_("QuickBooks refused to delete the fix for {0}: {1}").format(doc["item"], failure_reason(e)),
				title=_("Undo Stopped"),
			)
		left.remove(doc)
		deleted += 1
	store(connection.name, None)
	queue_check(connection)
	return {"deleted": deleted}


def queue_check(connection) -> None:
	from quickbooks_integration.setup.wizard import queue_readiness

	queue_readiness(connection)


def fix_view(connection_name: str) -> dict | None:
	"""For the Review step: the documents of the last fix, or None."""
	state = stored(connection_name)
	if not state:
		return None
	return {
		"method": state["method"],
		"count": len(state["made"]),
		"on": state["on"],
		"made": state["made"],
		"total_qty": sum(cint(d["qty"]) for d in state["made"]),
	}
