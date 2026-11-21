"""Scheduled jobs. Each function is one line in hooks.py."""

from quickbooks_migrate_sync.api.log import cleanup_old_logs


def daily_log_cleanup():
	cleanup_old_logs()
