app_name = "quickbooks_integration"
app_title = "QuickBooks Integration"
app_publisher = "Frappe Technologies"
app_description = "Bring over all your data from quickbooks & even perform 2-way sync till you're ready to adopt ERPNext fully. "
app_email = "developers@frappe.io"
app_license = "mit"

# Apps
# ------------------

required_apps = ["frappe/erpnext"]

# The desk boot carries the setup status, so the workspace alert shows with no wait.
extend_bootinfo = "quickbooks_integration.setup.workspace.extend_bootinfo"

# A new site (as in CI) gets the ERPNext setup before the tests run.
before_tests = "quickbooks_integration.tests.bootstrap.before_tests"

# Each item in the list will be shown as an app in the apps page
add_to_apps_screen = [
	{
		"name": app_name,
		# A rounded square: the desk draws this logo on a square tile in the apps screen and in the
		# sidebar header, where a round mark leaves the corners of the tile showing. The form row keeps
		# the round mark (quickbooks-logo.svg).
		"logo": "/assets/quickbooks_integration/images/quickbooks-app-logo.svg",
		# The tile has room for one word; the app keeps its full name elsewhere.
		"title": "QuickBooks",
		"route": "/desk/quickbooks",
		"has_permission": "quickbooks_integration.setup.roles.has_app_permission",
	}
]

# The dock, the rail down the left of the desk, is a document rather than a hook. Author it in
# Manage Dock on a developer-mode site and press Export to App, and it is written to
# `quickbooks_integration/dock/quickbooks_integration/quickbooks_integration.json` for git to carry. An app that ships none has no
# rail: its sidebar gets a switcher in the header instead.
#
# A companion app, one that extends a host app rather than standing on its own, says so with
# `mount_on` on that same record, and its entries are appended to the host's rail. Mounting keeps
# the companion off the apps screen, so it takes precedence over any add_to_apps_screen above.

# Includes in <head>
# ------------------

# The "Other" group of the QuickBooks sidebar closes again after the user leaves its pages.
app_include_js = ["/assets/quickbooks_integration/js/desk_sidebar.js", "quickbooks_integration.bundle.js"]
# The table, the summary strip, the tabs and the pages of the Sync and Review pages (the same
# components and styles as the TaxJar Transaction Sync page).
app_include_css = ["quickbooks_integration.bundle.css"]

# include js, css files in header of desk.html

# include js, css files in header of web template

# include custom scss in every website theme (without file extension ".scss")

# include js, css files in header of web form

# include js in page
page_js = {
	# Exceptions (design of 20 Dec 2026): the choice list is the radio card part of the setup.
	"quickbooks-review": ["public/js/quickbooks_setup/setup_components.js"],
	# The review page of the design of 20 Dec 2026: the radio card part and the samples.
	"quickbooks-components": [
		"public/js/quickbooks_setup/setup_components.js",
		"public/js/quickbooks_components/component_samples.js",
	],
	"quickbooks-setup": [
		# The radio card, the card box and the History timeline: the three parts of the design
		# that the component explorer has no component for.
		"public/js/quickbooks_setup/setup_components.js",
		"public/js/quickbooks_setup/steps_setup.js",
		"public/js/quickbooks_setup/steps_accounts.js",
		"public/js/quickbooks_setup/steps_accounts_tree.js",
		"public/js/quickbooks_setup/steps_fields.js",
		"public/js/quickbooks_setup/steps_history.js",
		"public/js/quickbooks_setup/steps_mapping.js",
		# The tabs of "Review Tax Templates" (design of 20 Dec 2026).
		"public/js/quickbooks_setup/steps_tax_review.js",
		"public/js/quickbooks_setup/steps_migrate.js",
		# Check Your Data and the screen after the move (design of 20 Dec 2026): after steps_migrate.js.
		"public/js/quickbooks_setup/steps_check.js",
		"public/js/quickbooks_setup/steps_done.js",
		"public/js/quickbooks_setup/steps_summary.js",
	]
}

# include js in doctype views
# The QuickBooks status badge on each synced document form (SPEC 8).
doctype_js = {
	doctype: "public/js/qbo_form_badge.js"
	for doctype in (
		"Sales Invoice",
		"Payment Entry",
		"Quotation",
		"Purchase Invoice",
		"Purchase Order",
		"Journal Entry",
		"Stock Reconciliation",
		"Stock Entry",
	)
}

# Svg Icons
# ------------------
# include app icons in desk

# Home Pages
# ----------

# application home page (will override Website Settings)

# website user home page (by Role)

# Generators
# ----------

# automatically create page for each record of this doctype

# automatically load and sync documents of this doctype from downstream apps

# Jinja
# ----------

# add methods and filters to jinja environment

# Installation
# ------------

after_install = "quickbooks_integration.setup.install.after_install"
after_migrate = ["quickbooks_integration.setup.install.after_migrate"]

# Uninstallation
# ------------

before_uninstall = "quickbooks_integration.setup.install.before_uninstall"
after_uninstall = "quickbooks_integration.setup.install.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument


# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument


# Build
# ------------------
# To hook into the build process


# To hook into the build process of other apps
# The list of apps being built is passed as an argument


# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config


# Awesome Bar
# -----------
# Extra search results: list of dicts with label, description, route, index.
# route: ["List", "ToDo"], "/desk/docs/some/page", or "https://example.com"

# Permissions
# -----------
# Permissions evaluated in scripted ways

#

# Document Events
# ---------------
# Hook on document methods and events

# The outbound hooks (SPEC 7.4, phase 7). A hook never fails the user's action.
_OUT = "quickbooks_integration.engine.outbound."
# OI-23: a deleted document of the app marks its record map row, so a new move posts it again.
_DELETED = "quickbooks_integration.engine.record_deleted.on_trash"
doc_events = {
	# The setup alert stays first in the QuickBooks workspace after a save in the desk editor.
	"Workspace": {"validate": "quickbooks_integration.setup.workspace.keep_alert"},
	**{
		doctype: {"on_submit": _OUT + "on_submit", "on_cancel": _OUT + "on_cancel", "on_trash": _DELETED}
		for doctype in (
			"Sales Invoice",
			"Purchase Invoice",
			"Payment Entry",
			"Journal Entry",
			"Quotation",
			"Purchase Order",
			"Stock Reconciliation",
			"Stock Entry",
			"Delivery Note",
			"Purchase Receipt",
			"Sales Order",
			"Material Request",
			"Supplier Quotation",
			"Work Order",
			"Asset",
			"Asset Capitalization",
			"Asset Value Adjustment",
			"Landed Cost Voucher",
			"Subcontracting Receipt",
		)
	},
	**{
		doctype: {"on_update": _OUT + "on_update_master", "on_trash": _DELETED}
		for doctype in (
			"Customer",
			"Supplier",
			"Item",
			"Account",
			"Payment Terms Template",
			"Mode of Payment",
			"Cost Center",
			"Employee",
		)
	},
	# D30: a file on a synced document goes to QBO in two-way sync.
	"File": {"after_insert": "quickbooks_integration.engine.attachments_out.on_file_insert"},
}
del _OUT, _DELETED

# Scheduled Tasks
# ---------------

# Keys that a full frappe.clear_cache() must keep. ERPNext clears the whole site cache when the
# migration makes some records (an Accounting Dimension, for example). Without this list, that clear
# removes the lock of a running chain, and the chain stops at its next hand-off with no error.
persistent_cache_keys = [
	"qbo_masters_lock:*",  # the lock of the migration chain (migrate/jobs.py)
	"qbo_masters_data:*",  # the lists that the masters slices share
	"qbo_opening_data:*",  # the data that the opening steps share
	"qbo_sync_lock:*",  # one sync job of a connection at a time (engine/sync_lock.py)
	"qbo_readiness_*",  # the readiness check: queued and checked flags
	"qbo_oauth_state*",  # the OAuth state between the Connect click and Intuit's return
	"qbo_full_pass_due:*",  # the daily full poll
]

scheduler_events = {
	"cron": {
		# The poll of each connection runs at its own interval; this job queues the due ones.
		"*/5 * * * *": ["quickbooks_integration.engine.poll.schedule_polls"],
		"*/15 * * * *": [
			"quickbooks_integration.engine.retry.retry_failures",
			# A webhook event that waits with no job (phase 10 review).
			"quickbooks_integration.api.webhooks.sweep_events",
		],
	},
	"daily_long": [
		"quickbooks_integration.tasks.daily_log_cleanup",
		# SPEC section 9: a token refresh for each connection with no calls for 30 days.
		"quickbooks_integration.tasks.daily_token_refresh",
		# D30: the attachments that QBO changed after the migration.
		"quickbooks_integration.engine.attachments.pull_daily",
		"quickbooks_integration.api.webhooks.cleanup_events",
	],
	# The full pass reads whole lists, for what the change feed misses. Weekly is enough: the
	# change feed reports deletes, and webhooks bring each change (14 Dec 2026).
	"weekly_long": [
		"quickbooks_integration.engine.poll.daily_full_pass",
	],
}

# Testing
# -------


# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.

# Overriding Methods
# ------------------------------
#
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps

# exempt linked doctypes from being automatically cancelled
#

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# The state row and the API log rows belong to the connection. after_delete removes the
# state row. Record map rows still block a delete.
ignore_links_on_delete = ["QuickBooks Connection State", "QuickBooks API Log"]

# Request Events
# ----------------

# Job Events
# ----------

# User Data Protection
# --------------------


# Authentication and authorization
# --------------------------------


# Automatically update python controller files with type annotations for this app.
export_python_type_annotations = True


# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.

# The data patterns of the Exceptions page as rows of Check Your Data (setup/check_groups.py).
qbo_check_rows = ["quickbooks_integration.engine.patterns_check.check_rows"]
