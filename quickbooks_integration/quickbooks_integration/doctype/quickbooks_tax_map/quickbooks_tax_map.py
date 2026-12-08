import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from quickbooks_integration.setup.connection_rules import check_record_company

SOURCE_FIELDS = ("connection", "qbo_tax_code_id", "qbo_tax_code_name", "tax_type", "qbo_rates")
TEMPLATE_FIELDS = (
	("sales_template", "Sales Taxes and Charges Template"),
	("purchase_template", "Purchase Taxes and Charges Template"),
	("item_tax_template", "Item Tax Template"),
)


class QuickBooksTaxMap(Document):
	def validate(self):
		self.validate_source_fields()
		self.validate_company()
		self.validate_status()

	def validate_source_fields(self):
		"""The QuickBooks values change only through the tax code load (flags.qbo_tax_sync)."""
		if self.flags.qbo_tax_sync:
			return
		before = None if self.is_new() else self.get_doc_before_save()
		changed = [
			f for f in SOURCE_FIELDS if (self.get(f) or None) != ((before.get(f) if before else None) or None)
		]
		rate_before = flt(before.rate_percent if before else 0, self.precision("rate_percent"))
		if flt(self.rate_percent, self.precision("rate_percent")) != rate_before:
			changed.append("rate_percent")
		for field in changed:
			frappe.throw(
				_("{0} comes from QuickBooks, so load the tax codes again on the Map taxes step of the company setup.").format(
					_(self.meta.get_label(field))
				),
				title=_("Field Set by QuickBooks"),
			)

	def validate_company(self):
		"""Each template and the tax account belong to the company of the connection."""
		company = frappe.db.get_value("QuickBooks Connection", self.connection, "company")
		for field, doctype in TEMPLATE_FIELDS:
			check_record_company(doctype, self.get(field), company)
		check_record_company("Account", self.tax_account, company, ledger=True)

	def validate_status(self):
		"""A code is mapped when each side it applies to has a template (tax_type)."""
		if self.status == "Mapped" and not self.templates_complete():
			frappe.throw(
				_("Tax code {0} applies to {1}, so select a template for each side.").format(
					self.qbo_tax_code_name or self.qbo_tax_code_id, _(self.tax_type or "Sales")
				),
				title=_("Template Missing"),
			)
		if self.status == "Needs Mapping" and self.templates_complete():
			self.status = "Mapped"

	def templates_complete(self) -> bool:
		if (self.qbo_rates or "").strip() == "[]":
			# A code with no QBO rate (an adjustment code, phase 8) posts no tax: no template.
			return True
		sides = {"Sales": ("sales_template",), "Purchase": ("purchase_template",)}.get(
			self.tax_type, ("sales_template", "purchase_template")
		)
		return all(self.get(field) for field in sides)


def on_doctype_update():
	frappe.db.add_unique(
		"QuickBooks Tax Map", ["connection", "qbo_tax_code_id"], constraint_name="unique_tax_code"
	)
