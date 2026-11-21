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
	make_custom_fields()


def before_uninstall():
	remove_custom_fields()
	remove_roles()
	frappe.clear_cache()


def after_uninstall():
	pass
