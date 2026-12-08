"""The sentences of a retryable failure (SPEC 7.4): one while the retry job still tries, one after
its last try, and one for a step that the user started, where no job tries again."""

from frappe import _


def retry_message(key: str) -> str:
	"""The sentence of a failure that the retry job tries again."""
	return _texts()[key][0]


def stopped_reason(reason: str | None, tries: int) -> str | None:
	"""The sentence after the last automatic try: the promise to try again is no longer true."""
	for later, stopped, _now in _texts().values():
		if reason == later:
			return stopped.format(tries)
	return reason


def now_message(message: str) -> str:
	"""The sentence of a retryable cause for a step that the user waits for."""
	for later, _stopped, now in _texts().values():
		if message == later:
			return now
	return message


def _texts() -> dict[str, tuple[str, str, str]]:
	return {
		"timeout": (
			_("QuickBooks did not answer in time, so the app tries again later."),
			_("QuickBooks did not answer in time on {0} tries, so click Retry."),
			_("QuickBooks did not answer in time, so try again."),
		),
		"unreachable": (
			_("ERPNext could not reach QuickBooks, so the app tries again later."),
			_("ERPNext could not reach QuickBooks on {0} tries, so check the network and click Retry."),
			_("ERPNext could not reach QuickBooks, so check the network and try again."),
		),
		"throttle": (
			_("QuickBooks got too many requests at once, so the app tries again later."),
			_("QuickBooks got too many requests on {0} tries, so click Retry later."),
			_("QuickBooks got too many requests at once, so try again in a minute."),
		),
		"server": (
			_("QuickBooks had a problem on its side, so the app tries again later."),
			_("QuickBooks had a problem on its side on {0} tries, so click Retry later."),
			_("QuickBooks had a problem on its side, so try again later."),
		),
		"unreadable": (
			_("QuickBooks sent an answer that the app cannot read, so the app tries again later."),
			_("QuickBooks sent an answer that the app cannot read on {0} tries, so click Retry later."),
			_("QuickBooks sent an answer that the app cannot read, so try again later."),
		),
		"paused": (
			_("The connection is paused or not connected, so the app sends the document later."),
			_("The connection was paused or not connected on {0} tries, so check it and click Retry."),
			_("The connection is paused or not connected, so check it and try again."),
		),
		"prepare": (
			_("The app could not prepare the document for QuickBooks, so it tries again later."),
			_(
				"The app could not prepare the document for QuickBooks on {0} tries, so check the Error Log and click Retry."
			),
			_("The app could not prepare the document for QuickBooks, so check the Error Log."),
		),
		"busy": (
			_("Another sync job of the connection was running, so the app tries again later."),
			_("Another sync job of the connection was running on {0} tries, so click Retry."),
			_("Another sync job of the connection is running, so try again in a minute."),
		),
	}
