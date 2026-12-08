"""QuickBooks failures in a wizard step action, as one titled sentence for the user."""

from contextlib import contextmanager

import frappe
from frappe import _

from quickbooks_integration.api.client import QuickBooksAuthError
from quickbooks_integration.api.errors import QuickBooksAPIError, action_message
from quickbooks_integration.api.transport import TransportError


@contextmanager
def quickbooks_errors():
	"""Turn a QuickBooks failure in a step action into one titled sentence for the user."""
	try:
		yield
	except QuickBooksAuthError as e:
		frappe.throw(str(e), title=_("Reconnect Needed"))
	except QuickBooksAPIError as e:
		frappe.throw(action_message(e), title=_("QuickBooks Error"))
	except TransportError:
		frappe.throw(
			_("QuickBooks is not reachable, so check the network."), title=_("QuickBooks Not Reachable")
		)
