"""The user that the sync jobs run as.

Intuit calls the webhook with no session, and Frappe runs a job as the user of the request that
queued it: Guest. ERPNext checks the rights of the current user while it fills a document (for
example `check_account_permission`), and `ignore_permissions` does not reach those checks. So a job
that no person started runs as one system user with the roles of the sync. The documents then
show that user, not Guest.
"""

from contextlib import contextmanager
from functools import wraps

import frappe

from quickbooks_integration.setup.roles import QUICKBOOKS_MANAGER

# A reserved domain (RFC 2606): no mail, for example a password reset, reaches a person.
SYNC_USER = "quickbooks-sync@example.com"
# ERPNext checks the read right of a payment, an account, a party and an item while it fills a
# document. The two ERPNext roles have those rights; the QuickBooks Manager has them in part.
SYNC_ROLES = (QUICKBOOKS_MANAGER, "Accounts User", "Stock User")


def ensure_sync_user() -> str:
	"""The sync user, made when it is missing. It has no password, so nobody can sign in as it."""
	if not frappe.db.exists("User", SYNC_USER):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": SYNC_USER,
				"first_name": "QuickBooks Sync",
				"send_welcome_email": 0,
				"roles": [{"role": role} for role in SYNC_ROLES],
			}
		).insert(ignore_permissions=True)
	elif missing := set(SYNC_ROLES) - set(frappe.get_roles(SYNC_USER)):
		user = frappe.get_doc("User", SYNC_USER)
		user.flags.ignore_permissions = True
		user.add_roles(*missing)
	return SYNC_USER


@contextmanager
def sync_user():
	previous = frappe.session.user
	frappe.set_user(ensure_sync_user())
	try:
		yield
	finally:
		frappe.set_user(previous)


def as_sync_user(job):
	"""Run a job as the sync user when no person started it: Guest (the webhook) or Administrator
	(the scheduler). A job that a person started keeps that person."""

	@wraps(job)
	def run(*args, **kwargs):
		if frappe.session.user not in ("Guest", "Administrator"):
			return job(*args, **kwargs)
		with sync_user():
			return job(*args, **kwargs)

	return run
