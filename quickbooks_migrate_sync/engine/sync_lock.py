"""The sync lock of a connection (phase 6): one sync job at a time."""

import frappe

# The lock of a sync job ends after this time, so a worker that dies cannot keep it.
JOB_LOCK_SECONDS = 2 * 3600


def lock_key(connection_name: str) -> str:
	return frappe.cache.make_key(f"qbo_sync_lock:{connection_name}")


def take_sync_lock(connection_name: str) -> str | None:
	"""One sync job of a connection at a time: the poll, the retry job, "Try again", and the bulk
	retry share this lock. SET with NX and EX is one command, so a blocked try never extends the
	lock, and a dead worker's lock ends after JOB_LOCK_SECONDS. Return the token, or None."""
	token = frappe.generate_hash(length=12)
	pipe = frappe.cache.pipeline()
	pipe.set(lock_key(connection_name), token, nx=True, ex=JOB_LOCK_SECONDS)
	(taken,) = pipe.execute()
	return token if taken else None


RELEASE = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end"


def release_sync_lock(connection_name: str, token: str | None) -> None:
	"""Free the lock only for its holder, in one atomic step (compare and delete)."""
	if token:
		frappe.cache.eval(RELEASE, 1, lock_key(connection_name), token)


def release_after_commit(connection_name: str, token: str | None) -> None:
	"""Free the lock after the work commits (or rolls back), so the next job sees committed rows.
	A test transaction never commits, so a test frees it at once."""
	if frappe.flags.in_test:
		release_sync_lock(connection_name, token)
		return
	frappe.db.after_commit.add(lambda: release_sync_lock(connection_name, token))
	frappe.db.after_rollback.add(lambda: release_sync_lock(connection_name, token))
