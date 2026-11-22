"""Phase 13: bring the QuickBooks sidebar and workspace of an existing site to wireframe W9.

A standard Sidebar or Workspace file is imported only when its date is newer than the copy on the
site, so the patch imports both again with force, then adds the setup alert. It runs again safely.
"""

from quickbooks_integration.setup.workspace import reload_sidebar_and_workspace


def execute():
	reload_sidebar_and_workspace()
