"""Masters cases that the US sandbox data has no example of: P3-S03 to P3-S08, P3-S10, P3-S12.

The US sandbox has no masked tax ID, no category, no bundle, no class, and no name on two
party types. These tests add such records by hand, in the shape of the recorded records.
"""

import frappe

from quickbooks_migrate_sync.engine.mapper import MapperContext
from quickbooks_migrate_sync.engine.registry import registry
from quickbooks_migrate_sync.mappers.masters import dimension, item, vendor
from quickbooks_migrate_sync.mappers.masters.customer import inbound as customer_inbound
from quickbooks_migrate_sync.mappers.masters.tax import inbound_tax_code
from quickbooks_migrate_sync.migrate.masters import run_entity
from quickbooks_migrate_sync.migrate.match import accept_pairs, find_pairs
from quickbooks_migrate_sync.tests.test_masters import MastersTestCase, make_company, masters_connection

META = {"SyncToken": "0", "MetaData": {"LastUpdatedTime": "2026-10-24T12:17:04-07:00"}}


class TestMastersCases(MastersTestCase):
	def ctx(self, connection=None):
		ctx = MapperContext.for_connection(connection or self.connection)
		ctx.data = self.data
		return ctx

	def test_p3_s03_a_masked_tax_id_is_not_stored(self):
		"""P3-S03: a masked tax ID is not stored. A plain one is."""
		masked = vendor.inbound(
			self.ctx(),
			{**META, "Id": "QMS-V1", "DisplayName": "QMS-TEST Masked", "TaxIdentifier": "XXX-XX-1234"},
			[],
		)
		self.assertFalse(frappe.db.get_value("Supplier", masked.name, "tax_id"))
		plain = vendor.inbound(
			self.ctx(),
			{**META, "Id": "QMS-V2", "DisplayName": "QMS-TEST Plain", "TaxIdentifier": "12-3456789"},
			[],
		)
		self.assertEqual(frappe.db.get_value("Supplier", plain.name, "tax_id"), "12-3456789")

	def test_p3_s04_one_name_as_customer_and_vendor_makes_two_records(self):
		"""P3-S04: a QBO name that exists as a customer and as a vendor creates both, with no error."""
		record = {**META, "Id": "QMS-BOTH", "DisplayName": "QMS-TEST Both Sides"}
		customer = customer_inbound(self.ctx(), record, [])
		supplier = vendor.inbound(self.ctx(), record, [])
		self.assertEqual((customer.doctype, supplier.doctype), ("Customer", "Supplier"))
		self.assertEqual(
			frappe.db.get_value("Customer", customer.name, "customer_name"), "QMS-TEST Both Sides"
		)
		self.assertEqual(
			frappe.db.get_value("Supplier", supplier.name, "supplier_name"), "QMS-TEST Both Sides"
		)

	def test_p3_s05_categories_become_item_groups_and_a_bundle_a_product_bundle(self):
		"""P3-S05: a category becomes an Item Group. A bundle becomes a Product Bundle of its lines."""
		ctx = self.ctx()
		category = {**META, "Id": "QMS-CAT", "Name": "QMS-TEST Category", "Type": "Category"}
		group = item.inbound(ctx, category, [category])
		ctx.remember("Item", "QMS-CAT", group.name)
		self.assertEqual(group.doctype, "Item Group")
		part = {
			**META,
			"Id": "QMS-PART",
			"Name": "QMS-TEST Part",
			"Type": "Service",
			"ParentRef": {"value": "QMS-CAT"},
		}
		part_item = item.inbound(ctx, part, [])
		ctx.remember("Item", "QMS-PART", part_item.name)
		self.assertEqual(frappe.db.get_value("Item", part_item.name, "item_group"), group.name)
		lines = {"ItemGroupLine": [{"ItemRef": {"value": "QMS-PART"}, "Qty": 2}]}
		kit = item.inbound(
			ctx,
			{**META, "Id": "QMS-KIT", "Name": "QMS-TEST Kit", "Type": "Group", "ItemGroupDetail": lines},
			[],
		)
		bundle = frappe.get_doc("Product Bundle", {"new_item_code": kit.name})
		self.assertEqual([(r.item_code, r.qty) for r in bundle.items], [(part_item.name, 2)])
		self.assertEqual(frappe.db.get_value("Item", kit.name, "is_stock_item"), 0)

	def test_p3_s06_classes_become_cost_centers_with_their_parent(self):
		"""P3-S06: with the default target, a class becomes a Cost Center under its parent class (D26)."""
		ctx = self.ctx()
		parent = {**META, "Id": "QMS-C1", "Name": "QMS-TEST Region", "FullyQualifiedName": "QMS-TEST Region"}
		child = {
			**META,
			"Id": "QMS-C2",
			"Name": "QMS-TEST East",
			"ParentRef": {"value": "QMS-C1"},
			"SubClass": True,
		}
		records = [parent, child]
		top = dimension.inbound_class(ctx, parent, records)
		ctx.remember("Class", "QMS-C1", top.name)
		east = dimension.inbound_class(ctx, child, records)
		self.assertEqual(top.doctype, "Cost Center")
		self.assertEqual(frappe.db.get_value("Cost Center", east.name, "parent_cost_center"), top.name)

	def test_p3_s07_a_code_the_module_cannot_map_goes_to_the_mapping_step(self):
		"""P3-S07: a tax code that the module cannot map (its rate has no account) stays Needs
		Mapping. It is not an error. (Phase 8: a code with no rate posts no tax, so the module maps
		it with no template; the test uses a rate with no account.)"""
		code = {
			**META,
			"Id": "QMS-EXEMPT",
			"Name": "QMS-TEST Exempt",
			"SalesTaxRateList": {"TaxRateDetail": [{"TaxRateRef": {"value": "QMS-NO-SUCH-RATE"}}]},
		}
		outcome = inbound_tax_code(self.ctx(), code, [])
		self.assertEqual(frappe.db.get_value("QuickBooks Tax Map", outcome.name, "status"), "Needs Mapping")

	def test_p3_s08_path_two_pairs_by_exact_name_and_creates_only_the_rest(self):
		"""P3-S08: the match step pairs records by exact name, and the masters step creates only the rest."""
		company = make_company("QMS Match Co", "QMSX")
		connection = masters_connection("9341458749300008", company, company_path="Existing Company")
		# Unique names: the class run made customers with the recorded names already.
		first = {**self.data["Customer"][0], "DisplayName": "QMS-TEST Paired Customer"}
		# A new record with no reference: the test connection migrated no terms or customer types.
		second = {**META, "Id": "QMS-NEW", "DisplayName": "QMS-TEST New Customer"}
		existing = frappe.get_doc(
			{"doctype": "Customer", "customer_name": first["DisplayName"], "customer_type": "Company"}
		).insert()
		data = {"Customer": [first, second]}
		stored = find_pairs(connection, data)
		pairs = [p for p in stored if p["qbo_id"] == first["Id"]]
		self.assertEqual(pairs[0]["name"], existing.name)
		keys = [{"entity": "Customer", "qbo_id": first["Id"]}]
		self.assertEqual(accept_pairs(connection, stored, keys), 1)
		with self.assertRaises(frappe.ValidationError, msg="an accepted pair is no longer a pair"):
			accept_pairs(connection, stored, keys)
		ctx = self.ctx(connection)
		run = run_entity(ctx, registry.get("Customer"), [first, second])
		self.assertEqual((run.records_created, run.records_skipped), (1, 1))
		row = frappe.db.get_value(
			"QuickBooks Record Map",
			{"connection": connection.name, "qbo_id": first["Id"], "qbo_entity": "Customer"},
			"document_name",
		)
		self.assertEqual(row, existing.name)

	def test_p3_s10_a_stopped_step_continues_from_its_cursor(self):
		"""P3-S10: a step that stops in the middle continues from the last stored record on the next run."""
		connection = masters_connection("9341458749300010", None)
		terms = self.data["Term"]
		entry = registry.get("Term")
		first = run_entity(self.ctx(connection), entry, terms, max_records=2)
		self.assertEqual((first.status, first.cursor), ("Running", "2"))
		second = run_entity(self.ctx(connection), entry, terms)
		self.assertEqual(second.name, first.name)
		self.assertEqual((second.status, second.cursor), ("Completed", str(len(terms))))
		rows = frappe.db.count("QuickBooks Record Map", {"connection": connection.name, "qbo_entity": "Term"})
		self.assertEqual(rows, len(terms))

	def test_p3_s12_a_shared_master_has_one_document_and_two_record_map_rows(self):
		"""P3-S12: a master that maps to records in two connections has two rows and one document."""
		connection = masters_connection("9341458749300012", None)
		method = self.data["PaymentMethod"][0]
		run_entity(self.ctx(connection), registry.get("PaymentMethod"), [method])
		names = frappe.get_all(
			"QuickBooks Record Map",
			filters={
				"qbo_entity": "PaymentMethod",
				"qbo_id": method["Id"],
				"connection": ("in", [connection.name, self.connection.name]),
			},
			pluck="document_name",
		)
		self.assertEqual(len(names), 2)
		self.assertEqual(len(set(names)), 1)
