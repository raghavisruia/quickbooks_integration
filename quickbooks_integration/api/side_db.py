"""A side database connection for small writes that other workers must see at once.

The token set, the connection status, and the call counter change while a long job
runs in its own transaction. A write inside that transaction stays invisible and holds
a row lock until the job ends. A write on the side connection commits alone and at
once, and the job transaction stays untouched (SPEC rule 4.3.4). Tests roll back, so
they run each operation on the test transaction instead.

Rule for callers: the job transaction never writes the rows that the side connection
writes (the state row and the token rows). A write of its own to such a row would wait
on the side connection's lock, or fail because the row changed after its snapshot.
"""

import frappe
from frappe.query_builder.utils import prepare_query

LOCK_WAIT_SECONDS = 5


def run_committed(operation):
	"""Run operation(db) on the side connection and commit only that connection."""
	if frappe.flags.in_test:
		return operation(frappe.db)
	db = fresh_connection()
	try:
		result = operation(db)
		db.commit()
		return result
	finally:
		db.close()


def run_read(operation):
	"""Run operation(db) on a fresh snapshot, so a commit by another worker is visible."""
	if frappe.flags.in_test:
		return operation(frappe.db)
	db = fresh_connection()
	try:
		return operation(db)
	finally:
		db.close()


def sql(db, query, as_dict: bool = False):
	"""Run a query builder object on the given connection with bound parameters."""
	statement, params = prepare_query(query)
	return db.sql(statement, params, as_dict=as_dict)


def fresh_connection():
	from frappe.database import get_db

	conf = frappe.local.conf
	db = get_db(
		socket=conf.db_socket,
		host=conf.db_host,
		port=conf.db_port,
		user=conf.db_user or conf.db_name,
		password=conf.db_password,
		cur_db_name=conf.db_name,
	)
	if db.db_type == "mariadb":
		# A lock conflict must fail fast with a clear error, not after 50 seconds.
		db.sql("set session innodb_lock_wait_timeout = %s", (LOCK_WAIT_SECONDS,))
		# Under REPEATABLE READ with snapshot isolation, a read followed by a write fails when
		# another worker committed in between. READ COMMITTED sees the latest row instead.
		db.sql("set session transaction isolation level read committed")
	return db
