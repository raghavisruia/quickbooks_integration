"""Install, migrate, and uninstall hooks. Each step runs again safely."""

import frappe

from quickbooks_migrate_sync.setup.custom_fields import make_custom_fields, remove_custom_fields
from quickbooks_migrate_sync.setup.roles import make_read_permissions, make_roles, remove_roles


def after_install():
	setup_app()


def after_migrate():
	setup_app()


def setup_app():
	make_roles()
	make_read_permissions()
	from quickbooks_migrate_sync.setup.auto_repeat import allow_auto_repeat

	allow_auto_repeat()
	# Last: its DDL commits, also the rows above, when an uninstall test makes them again.
	make_custom_fields()


def before_uninstall():
	from quickbooks_migrate_sync.setup.auto_repeat import remove_auto_repeat

	remove_custom_fields()
	remove_auto_repeat()
	remove_roles()
	frappe.clear_cache()


def after_uninstall():
	pass
