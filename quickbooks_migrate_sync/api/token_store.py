"""Shared connection state: tokens, status, expiry times, and the call counter.

The secrets live in `__Auth` under the connection name. The other values live in
`QuickBooks Connection State`, one row for each connection. Both are written only
through the side connection (side_db.py), so a write commits alone, other workers see
it at once, and the job transaction never holds a lock on them. The job transaction
never writes these rows, so a later write of its own cannot hit a changed row.

The `QuickBooks Connection` row keeps copies of the status and the expiry times for
the list view and the form. The form refreshes them on load, and the OAuth callback
and the Disconnect action write them in their own short requests.
"""

import frappe
from frappe.utils import add_to_date, cint, now_datetime
from frappe.utils.password import decrypt, encrypt
from pypika.terms import Case, Values

from quickbooks_migrate_sync.api import side_db

DOCTYPE = "QuickBooks Connection"
STATE_DOCTYPE = "QuickBooks Connection State"
TOKEN_FIELDS = ("access_token", "refresh_token")
STATE_FIELDS = (
	"status",
	"last_error",
	"access_token_expires_at",
	"refresh_token_expires_at",
	"calls_month",
	"calls_used_this_month",
	"token_version",
)
# The column value for a stored Password. Frappe skips a dummy like this on save.
DUMMY = "********"
STATUS_NOT_CONNECTED = "Not Connected"
STATUS_CONNECTED = "Connected"
STATUS_RECONNECT_NEEDED = "Reconnect Needed"
STATUS_DISCONNECTED = "Disconnected"


class TokenStore:
	def __init__(self, connection_name: str):
		self.name = connection_name
		self.connection = frappe.qb.DocType(DOCTYPE)
		self.state = frappe.qb.DocType(STATE_DOCTYPE)
		self.auth = frappe.qb.Table("__Auth")

	# ------------------------------------------------------------ public

	def read(self) -> dict:
		"""Return the committed tokens, expiry times, status, and counter."""
		return side_db.run_read(self._read)

	def write(self, access_token: str, refresh_token: str, expires_in: int, refresh_expires_in: int) -> dict:
		"""Store a token set and set the status to Connected. Return the new state values."""
		now = now_datetime()
		values = {
			"access_token_expires_at": add_to_date(now, seconds=cint(expires_in)),
			"refresh_token_expires_at": add_to_date(now, seconds=cint(refresh_expires_in)),
			"status": STATUS_CONNECTED,
			"last_error": None,
		}

		def operation(db):
			# The refresh token goes first, so a crash after it never loses the rotated value.
			self._upsert_secret(db, "refresh_token", refresh_token)
			self._upsert_secret(db, "access_token", access_token)
			self._upsert_state(db, values, bump_version=True)

		side_db.run_committed(operation)
		return values

	def set_status(self, status: str, reason: str | None = None) -> dict:
		values = {"status": status, "last_error": reason}
		side_db.run_committed(lambda db: self._upsert_state(db, values))
		return values

	def set_refresh_token(self, refresh_token: str) -> None:
		"""Store a refresh token from outside the OAuth flow, for example the sandbox token of the recorder."""

		def operation(db):
			self._upsert_secret(db, "refresh_token", refresh_token)
			self._upsert_state(db, {"access_token_expires_at": None, "status": STATUS_CONNECTED})

		side_db.run_committed(operation)

	def set_last_error(self, reason: str | None) -> None:
		side_db.run_committed(lambda db: self._upsert_state(db, {"last_error": reason}))

	def clear(self) -> dict:
		"""Remove both tokens and set the status to Disconnected."""
		values = {
			"access_token_expires_at": None,
			"refresh_token_expires_at": None,
			"status": STATUS_DISCONNECTED,
			"last_error": None,
		}

		def operation(db):
			condition = (self.auth.doctype == DOCTYPE) & (self.auth.name == self.name)
			side_db.sql(
				db,
				frappe.qb.from_(self.auth).delete().where(condition & self.auth.fieldname.isin(TOKEN_FIELDS)),
			)
			self._upsert_state(db, values)

		side_db.run_committed(operation)
		return values

	def add_metered_call(self, month: str) -> None:
		"""Add one to the counter of the month in one statement. A new month starts at one."""

		def operation(db):
			if db.db_type == "postgres":
				raise NotImplementedError("add_metered_call needs the MariaDB upsert expression.")
			count = self.state.calls_used_this_month
			next_count = (
				Case().when(self.state.calls_month == Values(self.state.calls_month), count + 1).else_(1)
			)
			self._upsert_state(
				db, {"calls_month": month, "calls_used_this_month": 1}, on_update={count: next_count}
			)

		side_db.run_committed(operation)

	# ------------------------------------------------------------ queries

	def _read(self, db) -> dict:
		result = {field: None for field in STATE_FIELDS}
		row_query = (
			frappe.qb.from_(self.connection)
			.select(
				self.connection.status,
				self.connection.access_token_expires_at,
				self.connection.refresh_token_expires_at,
			)
			.where(self.connection.name == self.name)
		)
		for row in side_db.sql(db, row_query, as_dict=True):
			result.update(row)
		state_query = frappe.qb.from_(self.state).select(*STATE_FIELDS).where(self.state.name == self.name)
		for row in side_db.sql(db, state_query, as_dict=True):
			# The state row owns every value. A missing status falls back to the row copy.
			result.update({k: v for k, v in row.items() if not (k == "status" and v is None)})
		result.update(self._read_secrets(db))
		return result

	def _read_secrets(self, db) -> dict:
		query = (
			frappe.qb.from_(self.auth)
			.select(self.auth.fieldname, self.auth.password)
			.where(
				(self.auth.doctype == DOCTYPE)
				& (self.auth.name == self.name)
				& self.auth.fieldname.isin(TOKEN_FIELDS)
				& (self.auth.encrypted == 1)
			)
		)
		secrets = dict.fromkeys(TOKEN_FIELDS)
		for fieldname, encrypted in side_db.sql(db, query):
			secrets[fieldname] = (
				decrypt(encrypted, key=f"{DOCTYPE}.{self.name}.{fieldname}") if encrypted else None
			)
		return secrets

	def _row_status(self, db) -> str:
		"""The status a new state row starts with: the copy on the connection row."""
		query = (
			frappe.qb.from_(self.connection)
			.select(self.connection.status)
			.where(self.connection.name == self.name)
		)
		rows = side_db.sql(db, query)
		return (rows[0][0] if rows and rows[0][0] else None) or STATUS_NOT_CONNECTED

	def _upsert_secret(self, db, fieldname: str, value: str) -> None:
		columns = (
			self.auth.doctype,
			self.auth.name,
			self.auth.fieldname,
			self.auth.password,
			self.auth.encrypted,
		)
		query = (
			frappe.qb.into(self.auth)
			.columns(*columns)
			.insert(DOCTYPE, self.name, fieldname, encrypt(value), 1)
		)
		if db.db_type == "postgres":
			query = query.on_conflict(self.auth.doctype, self.auth.name, self.auth.fieldname).do_update(
				self.auth.password
			)
		else:
			query = query.on_duplicate_key_update(self.auth.password, Values(self.auth.password))
		side_db.sql(db, query)

	def _upsert_state(
		self, db, values: dict, bump_version: bool = False, on_update: dict | None = None
	) -> None:
		"""Insert the state row or update the given columns of it.

		`on_update` maps a column to the expression it gets when the row exists already.
		"""
		now = str(now_datetime())
		clean = {k: (str(v) if hasattr(v, "isoformat") else v) for k, v in values.items()}
		base = {
			"name": self.name,
			"connection": self.name,
			"creation": now,
			"modified": now,
			"owner": "Administrator",
			"modified_by": "Administrator",
			"docstatus": 0,
			"idx": 0,
			"token_version": 1 if bump_version else 0,
			"status": self._row_status(db),
			**clean,
		}
		columns = [self.state[k] for k in base]
		query = frappe.qb.into(self.state).columns(*columns).insert(*base.values())
		updates = {**clean, "modified": now}
		if db.db_type == "postgres":
			query = query.on_conflict(self.state.name)
			for key, value in updates.items():
				query = query.do_update(self.state[key], value)
			if bump_version:
				query = query.do_update(self.state.token_version, self.state.token_version + 1)
		else:
			# MariaDB applies the assignments left to right, so an expression that reads an old
			# column value comes first, and the plain assignments skip the columns it sets.
			handled = {column.name for column in (on_update or {})}
			for column, expression in (on_update or {}).items():
				query = query.on_duplicate_key_update(column, expression)
			for key in updates:
				if key not in handled:
					query = query.on_duplicate_key_update(self.state[key], Values(self.state[key]))
			if bump_version:
				query = query.on_duplicate_key_update(self.state.token_version, self.state.token_version + 1)
		side_db.sql(db, query)
