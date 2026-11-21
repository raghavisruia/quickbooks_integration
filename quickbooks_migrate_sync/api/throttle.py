"""Keep the request rate for one realm under the Intuit limits."""

import math
import time

import frappe

from quickbooks_migrate_sync.api.constants import (
	MAX_REQUESTS_PER_MINUTE,
	MAX_REQUESTS_PER_SECOND,
	THROTTLE_WAIT_SECONDS,
)


class Throttle:
	"""Counts requests in Redis for each second and each minute.

	The clock and the sleep function can be replaced, so tests are deterministic.
	"""

	def __init__(self, realm_id: str, clock=time.time, sleep=time.sleep):
		self.realm_id = realm_id or "none"
		self.clock = clock
		self.sleep = sleep

	def wait_for_slot(self) -> float:
		"""Block until the next request fits the limits. Return the seconds waited."""
		waited = 0.0
		while True:
			delay = self._take_slot(self.clock())
			if delay <= 0:
				return waited
			self.sleep(delay)
			waited += delay

	def wait_after_throttled(self, retry_after: str | None = None) -> float:
		"""Intuit answered 429. Wait the time it asked for, or the documented 60 seconds."""
		try:
			delay = float(retry_after) if retry_after else THROTTLE_WAIT_SECONDS
		except ValueError:
			delay = THROTTLE_WAIT_SECONDS
		self.sleep(delay)
		return delay

	def _take_slot(self, now: float) -> float:
		"""Count this request with atomic INCR calls. Return the delay when a limit is full."""
		if self._bump(self._second_key(now), 2) > MAX_REQUESTS_PER_SECOND:
			return math.floor(now) + 1 - now
		if self._bump(self._minute_key(now), 61) > MAX_REQUESTS_PER_MINUTE:
			return (math.floor(now / 60) + 1) * 60 - now
		return 0

	@staticmethod
	def _bump(key: str, ttl: int) -> int:
		full_key = frappe.cache.make_key(key)
		count = frappe.cache.incr(full_key)
		frappe.cache.expire(full_key, ttl)
		return int(count)

	def _second_key(self, now: float) -> str:
		return f"qbo_rate:{self.realm_id}:s:{int(now)}"

	def _minute_key(self, now: float) -> str:
		return f"qbo_rate:{self.realm_id}:m:{int(now // 60)}"
