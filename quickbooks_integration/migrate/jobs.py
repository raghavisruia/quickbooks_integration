"""Background job of the masters step (SPEC 9: migration steps run on the long queue)."""

import json
import pickle

import frappe
from frappe import _
from frappe.utils import now_datetime

from quickbooks_integration.api.query import query_all
from quickbooks_integration.migrate.masters import OPEN_STATUSES, read_data, run_masters
from quickbooks_integration.migrate.match import MATCHERS, find_pairs
from quickbooks_integration.reconcile.counts import check_counts

# The setup page listens to this one event for each job of its steps (Phase 11).
PROGRESS_EVENT = "qbo_setup_progress"
# Records in one job. The framework commits at the end of each job, so a slice is the unit
# that a crash can lose. The next slice is a new job.
SLICE = 200
DATA_TTL = 6 * 3600
JOB_TIMEOUT = 3600
LOCK_TTL = 2 * 3600


def take_lock(connection_name: str, holder: str, message: str) -> None:
	"""Take the lock of the connection in one Redis transaction: SETNX and EXPIRE together, so
	two starts cannot both pass and a dead worker cannot leave a lock with no expiry. The value
	is pickled, as `set_value` stores it, so `get_value` reads it back (the chain of a slice)."""
	# One SET NX EX: a failed take does not renew the expiry of a lock that a dead worker left
	# (phase 10 review).
	taken = frappe.cache.execute_command(
		"SET", frappe.cache.make_key(lock_key(connection_name)), pickle.dumps(holder), "NX", "EX", LOCK_TTL
	)
	if not taken:
		frappe.throw(message, title=_("Migration Running"))


def lock_key(connection_name: str) -> str:
	return f"qbo_masters_lock:{connection_name}"


def queue_masters(
	connection,
	slice_no: int = 0,
	user: str | None = None,
	chain: str | None = None,
	then_opening: bool = False,
) -> dict:
	"""Queue one slice. Slice 0 starts a chain and takes the lock of the connection (SPEC 9).
	With `then_opening`, a PASS of the counts check at the end queues the opening (Phase 11)."""
	if not slice_no:
		chain = frappe.generate_hash(length=12)
		take_lock(connection.name, chain, _("The migration is running, so wait for it to end."))
	else:
		# Refresh only this chain's lock. A newer chain that took an expired lock keeps it.
		if frappe.cache.get_value(lock_key(connection.name)) not in (None, chain):
			return {"queued": False}
		frappe.cache.set_value(lock_key(connection.name), chain, expires_in_sec=LOCK_TTL)
	frappe.enqueue(
		"quickbooks_integration.migrate.jobs.masters_job",
		queue="long",
		timeout=JOB_TIMEOUT,
		job_id=f"qbo-masters::{connection.name}::{chain}::{slice_no}",
		deduplicate=True,
		enqueue_after_commit=True,
		connection_name=connection.name,
		slice_no=slice_no,
		chain=chain,
		user=user or frappe.session.user,
		then_opening=then_opening,
	)
	return {"queued": True}


def masters_job(
	connection_name: str,
	slice_no: int = 0,
	user: str | None = None,
	chain: str | None = None,
	then_opening: bool = False,
) -> None:
	"""Worker: map one slice of the masters. The lists are read once and kept in the cache.

	The job writes no connection row, so the long read and the writes can share one
	transaction. A document that a user changes during the read fails with MariaDB error
	1020 in its savepoint, and the next run tries it again.
	"""
	try:
		map_slice(connection_name, slice_no, user, chain, then_opening)
	except Exception as e:
		# The open runs fail with the reason, so the page stops waiting and shows it.
		frappe.db.rollback()
		fail_runs(connection_name, "masters", e)
		release_after_commit(connection_name, user)


# The mark of a fault in the code in a stored job error. The page shows a plain sentence for it.
FAULT_MARK = "[fault] "


def is_user_error(error: Exception) -> bool:
	"""True for an error whose text is a sentence for the user."""
	from quickbooks_integration.api.client import QuickBooksAuthError
	from quickbooks_integration.api.errors import QuickBooksAPIError, QuickBooksReportBasisError

	user = (frappe.ValidationError, frappe.PermissionError, QuickBooksAuthError, QuickBooksAPIError)
	return isinstance(error, (*user, QuickBooksReportBasisError))


def error_text(error: Exception) -> str:
	"""The stored text of a job error: the sentence of a user error; the one-sentence message of a
	network error or a QuickBooks answer; else the class and text of the fault, with FAULT_MARK."""
	from quickbooks_integration.api.errors import QuickBooksAPIError, classify_error
	from quickbooks_integration.api.transport import TransportError

	if isinstance(error, TransportError | QuickBooksAPIError):
		info = classify_error(error)
		# The message of a call says that the call runs again; a job does not (round 4 of phase 13).
		return _("QuickBooks did not complete the request. Try again.") if info.retryable else info.message
	text = frappe.utils.strip_html(str(error)).strip()
	if is_user_error(error) and text:
		return text
	return f"{FAULT_MARK}{type(error).__name__}: {text}"


def release_after_commit(connection_name: str, user: str | None, step: str = "migrate") -> None:
	"""Free the lock and tell the page only after the job's writes are committed, so the page
	never reads "not running" before the result or the failure exists."""

	def release():
		frappe.cache.delete_value(lock_key(connection_name))
		publish(connection_name, user, None, step)

	frappe.db.after_commit.add(release)


def fail_runs(connection_name: str, step: str, error: Exception) -> None:
	"""Mark the open runs Failed. A failure before the first run stores one Failed run. The stored
	text is a sentence for the user, or a fault in the code with the mark FAULT_MARK, which the page
	shows as one plain sentence (rounds 2 and 3 of phase 13)."""
	reason = error_text(error)[:500]
	failed = {"status": "Failed", "error": reason, "ended_at": now_datetime()}
	names = frappe.get_all(
		"QuickBooks Sync Run",
		filters={
			"connection": connection_name,
			"step": ("like", f"{step}:%"),
			"status": ("in", OPEN_STATUSES),
		},
		pluck="name",
	)
	for name in names:
		frappe.db.set_value("QuickBooks Sync Run", name, failed)
	if not names:
		store_result(connection_name, step, {}, failed)
	frappe.log_error(
		title=f"QuickBooks {step} job failed",
		reference_doctype="QuickBooks Connection",
		reference_name=connection_name,
	)


def map_slice(
	connection_name: str, slice_no: int, user: str | None, chain: str | None, then_opening: bool = False
) -> None:
	from quickbooks_integration.api.client import QuickBooksClient

	connection = frappe.get_doc("QuickBooks Connection", connection_name)
	key = f"qbo_masters_data:{connection_name}"
	data = frappe.cache.get_value(key) if slice_no else None
	if data is None:
		data = read_data(QuickBooksClient(connection))
		frappe.cache.set_value(key, data, expires_in_sec=DATA_TTL)
	runs = run_masters(connection, data, max_records=SLICE, chain=chain)
	for run in runs:
		publish(connection_name, user, run)
	if runs and runs[-1].status == "Running":
		queue_masters(connection, slice_no + 1, user, chain, then_opening)
		return
	r1 = check_counts(connection_name, data)
	store_result(connection_name, "R1", r1)
	frappe.cache.delete_value(key)
	after_masters(connection, r1, user, chain, then_opening)


def after_masters(connection, r1: dict, user: str | None, chain: str | None, then_opening: bool) -> None:
	"""The end of the masters chain. In the chain of "Start migration", a PASS of the counts check
	queues the opening; it keeps the lock of this chain, so no other job starts between the two
	(P11-S10). A FAIL stops the chain: the R1 rows hold the reason, and "Resume" starts again."""
	if then_opening and r1["result"] == "PASS":
		from quickbooks_integration.migrate.opening_jobs import queue

		queue(connection, "opening_job", "opening", chain=chain, user=user)
		# After the commit, so the page reads the stored result.
		frappe.db.after_commit.add(lambda: publish(connection.name, user, None))
		return
	release_after_commit(connection.name, user)


def queue_match(connection) -> dict:
	frappe.enqueue(
		"quickbooks_integration.migrate.jobs.match_job",
		queue="long",
		job_id=f"qbo-match::{connection.name}",
		deduplicate=True,
		enqueue_after_commit=True,
		connection_name=connection.name,
		user=frappe.session.user,
	)
	return {"queued": True}


def match_job(connection_name: str, user: str | None = None) -> None:
	"""Worker: read the four lists of the match step and store the pairs on a Sync Run."""
	from quickbooks_integration.api.client import QuickBooksClient

	connection = frappe.get_doc("QuickBooks Connection", connection_name)
	client = QuickBooksClient(connection)
	try:
		from quickbooks_integration.api.batch import read_lists

		data = read_lists(client, list(MATCHERS))
		store_result(connection_name, "match", {"pairs": find_pairs(connection, data)})
	except Exception as e:
		frappe.db.rollback()
		fail_runs(connection_name, "match", e)
	publish(connection_name, user, None)


def store_result(connection_name: str, step: str, result: dict, values: dict | None = None) -> None:
	frappe.get_doc(
		{
			"doctype": "QuickBooks Sync Run",
			"connection": connection_name,
			"run_type": "Reconciliation" if step == "R1" else "Migration Step",
			"step": step,
			"status": "Completed",
			"started_at": now_datetime(),
			"ended_at": now_datetime(),
			"detail": json.dumps(result, default=str),
			**(values or {}),
		}
	).insert(ignore_permissions=True)


def latest_result(connection_name: str, step: str) -> dict | None:
	detail = frappe.db.get_value(
		"QuickBooks Sync Run",
		{"connection": connection_name, "step": step, "status": "Completed"},
		"detail",
		order_by="creation desc",
	)
	return json.loads(detail) if detail else None


def publish(connection_name: str, user: str | None, run, step: str = "migrate") -> None:
	"""Tell the setup step to read the state again. `run` is None when a job ends."""
	message = {"connection": connection_name, "done": run is None, "step": step}
	if run:
		message.update({"run": run.step, "cursor": run.cursor, "read": run.records_read})
	frappe.publish_realtime(PROGRESS_EVENT, message, user=user)


def masters_job_running(connection_name: str) -> bool:
	"""True while a masters chain holds the lock of the connection."""
	return bool(frappe.cache.exists(lock_key(connection_name)))


JOB_STEPS = (
	"masters",
	"match",
	# "tax" is not here: the Map taxes step shows a tax failure (tax_failure), and a later tax load
	# clears it there.
	"opening",
	"opening:ledger",
	"opening:invoices",
	"opening:bills",
	"opening:parties",
	"opening:stock",
	"opening:history",
	"opening:extras",
	"reconcile",
)


# A later good run of one of these steps clears an older failure. The tax step has its own
# list: only a later load of the tax codes clears its failure (setup/wizard.py).
GOOD_STEPS = ("R1", "match", "reconcile")


def last_failure(
	connection_name: str, steps: tuple = JOB_STEPS, good_steps: tuple = GOOD_STEPS
) -> str | None:
	"""The reason of a failed job of these steps that came after the last good result."""
	row = frappe.db.get_value(
		"QuickBooks Sync Run",
		{"connection": connection_name, "step": ("in", steps), "status": "Failed"},
		["creation", "error"],
		order_by="creation desc",
		as_dict=True,
	)
	good = frappe.db.get_value(
		"QuickBooks Sync Run",
		{
			"connection": connection_name,
			"step": ("in", good_steps),
			"status": "Completed",
		},
		"creation",
		order_by="creation desc",
	)
	return row.error if row and (not good or row.creation > good) else None


def queue_tax_codes(connection) -> dict:
	"""The tax mapping step reads four lists and maps the accounts, so it runs as a job (SPEC 9).
	It takes the lock of the masters chain: the two write the same runs and rows."""
	take_lock(connection.name, "tax", _("A migration job is running, so load the tax codes after it ends."))
	frappe.enqueue(
		"quickbooks_integration.migrate.jobs.tax_job",
		queue="long",
		timeout=JOB_TIMEOUT,
		# The lock stops a second load; a new id keeps a job that is still ending from swallowing it.
		job_id=f"qbo-tax::{connection.name}::{frappe.generate_hash(length=8)}",
		deduplicate=True,
		enqueue_after_commit=True,
		connection_name=connection.name,
		user=frappe.session.user,
	)
	return {"queued": True}


def tax_job(connection_name: str, user: str | None = None) -> None:
	from quickbooks_integration.api.client import QuickBooksClient
	from quickbooks_integration.setup.taxes import load_and_map

	try:
		connection = frappe.get_doc("QuickBooks Connection", connection_name)
		load_and_map(connection, QuickBooksClient(connection))
	except Exception as e:
		frappe.db.rollback()
		fail_runs(connection_name, "tax", e)
	release_after_commit(connection_name, user, "taxes")
