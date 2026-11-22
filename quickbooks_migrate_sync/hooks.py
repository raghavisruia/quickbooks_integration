app_name = "quickbooks_migrate_sync"
app_title = "QuickBooks Migrate Sync"
app_publisher = "Frappe Technologies"
app_description = "Bring over all your data from quickbooks & even perform 2-way sync till you're ready to adopt ERPNext fully. "
app_email = "developers@frappe.io"
app_license = "mit"

# Apps
# ------------------

required_apps = ["frappe/erpnext"]

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "quickbooks_migrate_sync",
# 		"logo": "/assets/quickbooks_migrate_sync/logo.png",
# 		"title": "Quickbooks Migrate Sync",
# 		"route": "/quickbooks_migrate_sync",
# 		"has_permission": "quickbooks_migrate_sync.api.permission.has_app_permission",
# 	}
# ]

# The dock, the rail down the left of the desk, is a document rather than a hook. Author it in
# Manage Dock on a developer-mode site and press Export to App, and it is written to
# `quickbooks_migrate_sync/dock/quickbooks_migrate_sync/quickbooks_migrate_sync.json` for git to carry. An app that ships none has no
# rail: its sidebar gets a switcher in the header instead.
#
# A companion app, one that extends a host app rather than standing on its own, says so with
# `mount_on` on that same record, and its entries are appended to the host's rail. Mounting keeps
# the companion off the apps screen, so it takes precedence over any add_to_apps_screen above.

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/quickbooks_migrate_sync/css/quickbooks_migrate_sync.css"
# app_include_js = "/assets/quickbooks_migrate_sync/js/quickbooks_migrate_sync.js"

# include js, css files in header of web template
# web_include_css = "/assets/quickbooks_migrate_sync/css/quickbooks_migrate_sync.css"
# web_include_js = "/assets/quickbooks_migrate_sync/js/quickbooks_migrate_sync.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "quickbooks_migrate_sync/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}
page_js = {
	"quickbooks-setup": [
		"public/js/quickbooks_setup/steps_setup.js",
		"public/js/quickbooks_setup/steps_mapping.js",
		"public/js/quickbooks_setup/steps_migrate.js",
		"public/js/quickbooks_setup/steps_reconcile.js",
		"public/js/quickbooks_setup/steps_final.js",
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
	)
}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_kanban_js = {"doctype" : "public/js/doctype_kanban.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "quickbooks_migrate_sync/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "quickbooks_migrate_sync.utils.jinja_methods",
# 	"filters": "quickbooks_migrate_sync.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "quickbooks_migrate_sync.install.before_install"
after_install = "quickbooks_migrate_sync.setup.install.after_install"
after_migrate = ["quickbooks_migrate_sync.setup.install.after_migrate"]

# Uninstallation
# ------------

before_uninstall = "quickbooks_migrate_sync.setup.install.before_uninstall"
after_uninstall = "quickbooks_migrate_sync.setup.install.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "quickbooks_migrate_sync.utils.before_app_install"
# after_app_install = "quickbooks_migrate_sync.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "quickbooks_migrate_sync.utils.before_app_uninstall"
# after_app_uninstall = "quickbooks_migrate_sync.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "quickbooks_migrate_sync.build.after_build"

# To hook into the build process of other apps
# The list of apps being built is passed as an argument

# after_app_build = "quickbooks_migrate_sync.build.after_app_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "quickbooks_migrate_sync.notifications.get_notification_config"

# Awesome Bar
# -----------
# Extra search results: list of dicts with label, description, route, index.
# route: ["List", "ToDo"], "/desk/docs/some/page", or "https://example.com"
# awesomebar_search = ["quickbooks_migrate_sync.search.awesomebar_results"]

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# Document Events
# ---------------
# Hook on document methods and events

# The outbound hooks (SPEC 7.4, phase 7). A hook never fails the user's action.
_OUT = "quickbooks_migrate_sync.engine.outbound."
doc_events = {
	**{
		doctype: {"on_submit": _OUT + "on_submit", "on_cancel": _OUT + "on_cancel"}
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
		doctype: {"on_update": _OUT + "on_update_master"}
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
	"File": {"after_insert": "quickbooks_migrate_sync.engine.attachments_out.on_file_insert"},
}
del _OUT

# Scheduled Tasks
# ---------------

scheduler_events = {
	"cron": {
		# The poll of each connection runs at its own interval; this job queues the due ones.
		"*/5 * * * *": ["quickbooks_migrate_sync.engine.poll.schedule_polls"],
		"*/15 * * * *": ["quickbooks_migrate_sync.engine.retry.retry_failures"],
	},
	"daily_long": [
		"quickbooks_migrate_sync.tasks.daily_log_cleanup",
		"quickbooks_migrate_sync.engine.poll.daily_full_pass",
		# D30: the attachments that QBO changed after the migration.
		"quickbooks_migrate_sync.engine.attachments.pull_daily",
	],
}

# Testing
# -------

# before_tests = "quickbooks_migrate_sync.install.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
# extend_doctype_class = {
# 	"Task": "quickbooks_migrate_sync.custom.task.CustomTaskMixin"
# }

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "quickbooks_migrate_sync.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "quickbooks_migrate_sync.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# The state row and the API log rows belong to the connection. after_delete removes the
# state row. Record map rows still block a delete.
ignore_links_on_delete = ["QuickBooks Connection State", "QuickBooks API Log"]

# Request Events
# ----------------
# before_request = ["quickbooks_migrate_sync.utils.before_request"]
# after_request = ["quickbooks_migrate_sync.utils.after_request"]

# Job Events
# ----------
# before_job = ["quickbooks_migrate_sync.utils.before_job"]
# after_job = ["quickbooks_migrate_sync.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"quickbooks_migrate_sync.auth.validate"
# ]

# on_social_login = "quickbooks_migrate_sync.auth.on_social_login"

# Automatically update python controller files with type annotations for this app.
export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []
