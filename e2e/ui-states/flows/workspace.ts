import { expect, type Locator } from "@playwright/test";
import { setup } from "xstate";
import { defineFlow } from "../flow";
import type { Hold, Scene } from "../scene";

type Event =
	| { type: "LOADS" }
	| { type: "NOT_SET_UP" }
	| { type: "FAILS" }
	| { type: "OPEN_OTHER" }
	| { type: "CLOSE_SYNC" }
	| { type: "OPEN_API_LOGS" }
	| { type: "GO_HOME" }
	| { type: "OPEN_MENU" }
	| { type: "HOVER_APPS" }
	| { type: "NARROW" }
	| { type: "OPEN_NAV" };

const STATUS = /quickbooks_setup\.get_setup_status/;
const holds = new WeakMap<Scene, Hold>();
/** Scenes whose status answer says no connection has a finished setup. */
const notSetUp = new WeakSet<Scene>();

/**
 * Opens a desk route and waits for `ready`. While other captures boot the desk at the same moment,
 * the dev server sometimes answers the page itself with "500 : There was an error building this
 * page"; one more load gets it.
 */
async function openDesk(scene: Scene, path: string, ready: Locator): Promise<void> {
	const broken = scene.page.getByText("There was an error building this page");
	for (let attempt = 0; attempt < 3; attempt++) {
		await scene.goto(path);
		await expect(ready.or(broken).first()).toBeVisible();
		if (await ready.first().isVisible()) return;
	}
	await expect(ready.first()).toBeVisible();
}

const alertSlot = (scene: Scene) => scene.page.locator("[data-qbo-setup-alert-slot]");
const section = (scene: Scene, label: string) =>
	scene.page.locator(`.body-sidebar .sidebar-item-container.section-item[item-name="${label}"]`);
const nested = (scene: Scene, label: string) => section(scene, label).locator("> .nested-container");

/**
 * The QuickBooks workspace (/desk/quickbooks) and its sidebar. The setup alert is a Custom HTML
 * Block whose script picks "pending", "done" or nothing from one status call; the sidebar groups are
 * the desk's Section Breaks, and desk_sidebar.js closes the `keep_closed` group "Other" again when
 * the route leaves its pages.
 */
const machine = setup({ types: { events: {} as Event } }).createMachine({
	id: "workspace",
	initial: "statusLoading",
	states: {
		statusLoading: {
			meta: {
				description:
					"The setup status is in flight: the cards show, and the alert slot above them is kept blank at its height.",
			},
			on: { LOADS: "setUp", NOT_SET_UP: "setupPending", FAILS: "alertHidden" },
		},
		setUp: {
			meta: {
				description:
					"A connection has a finished setup: the green alert with Review configuration, the Sync, Reports and Other cards, the Sync group open and Other closed.",
			},
			on: {
				OPEN_OTHER: "otherOpen",
				CLOSE_SYNC: "syncClosed",
				OPEN_MENU: "sidebarMenu",
				NARROW: "phone",
			},
		},
		setupPending: {
			meta: {
				description:
					"Shaped: no connection has a finished setup, so the alert is blue with Go to guided setup.",
			},
		},
		alertHidden: {
			meta: {
				description:
					"Shaped: the status call fails, the alert slot closes and only the cards show, with no word about the failure.",
			},
		},
		otherOpen: {
			meta: { description: "The user opened the Other group: API Logs, Settings and Field Maps." },
			on: { OPEN_API_LOGS: "apiLogsPage" },
		},
		apiLogsPage: {
			meta: {
				description: "On the API log list the Other group stays open, with API Logs as the active item.",
			},
			on: { GO_HOME: "otherClosedAgain" },
		},
		otherClosedAgain: {
			meta: {
				description: "Back on Home, desk_sidebar.js has closed the Other group again; the Sync group is still open.",
			},
		},
		syncClosed: {
			meta: { description: "The user closed the Sync group: its Sync and Review links are hidden." },
		},
		sidebarMenu: {
			meta: { description: "The sidebar header menu is open: Apps, Edit Sidebar and Help." },
			on: { HOVER_APPS: "appSwitcher" },
		},
		appSwitcher: {
			meta: {
				description:
					"The app switcher under Apps: ERPNext, QuickBooks with its own logo, Framework, and All apps.",
			},
		},
		phone: {
			meta: {
				description:
					"At phone width (390 px) the sidebar is gone: the cards stack in one column and the bottom bar takes the navigation.",
			},
			on: { OPEN_NAV: "phoneNav" },
		},
		phoneNav: {
			meta: {
				description:
					"At phone width, a tap on the QuickBooks title opens the sidebar as a bottom sheet with the same groups.",
			},
		},
	},
});

export default defineFlow<Event>({
	id: "workspace",
	title: "Workspace and sidebar",
	source:
		"setup/workspace.py: ALERT_SCRIPT (pending | done | none from get_setup_status), CARDS_SCRIPT; sidebar/quickbooks/quickbooks.json (keep_closed on Other); public/js/desk_sidebar.js: collapse_unvisited_sidebar_groups()",
	machine,
	async enter(scene) {
		await scene.page.route(STATUS, async (route) => {
			if (!notSetUp.has(scene)) return route.fallback();
			const response = await route.fetch();
			const body = await response.json();
			body.message = { ...body.message, any_complete: false };
			await route.fulfill({ response, json: body });
		});
		holds.set(scene, await scene.hold(STATUS));
		await openDesk(scene, "/desk/quickbooks", scene.page.locator(".qbo-card"));
		await expect(scene.page.locator("[data-qbo-setup-alert]").first()).toBeHidden();
	},
	events: {
		async LOADS(scene) {
			await holds.get(scene)!.release();
			await expect(scene.page.getByText("QuickBooks Integration is set up")).toBeVisible();
		},
		async NOT_SET_UP(scene) {
			notSetUp.add(scene);
			await holds.get(scene)!.release();
			await expect(scene.page.getByText("Set up QuickBooks Integration")).toBeVisible();
		},
		async FAILS(scene) {
			await holds.get(scene)!.abort();
			await expect(alertSlot(scene)).toBeHidden();
		},
		async OPEN_OTHER(scene) {
			await section(scene, "Other").locator(".drop-icon").click();
			await expect(nested(scene, "Other").getByText("API Logs")).toBeVisible();
		},
		async OPEN_API_LOGS(scene) {
			await nested(scene, "Other").getByText("API Logs").click();
			await expect(scene.page).toHaveURL(/quickbooks-api-log/);
			await expect(scene.page.locator(".list-row-container").first()).toBeVisible();
			await expect(nested(scene, "Other").locator(".active-sidebar")).toBeVisible();
		},
		async GO_HOME(scene) {
			await scene.page.locator('.body-sidebar .sidebar-item-container[item-name="Home"] a').click();
			await expect(scene.page.locator(".qbo-card").first()).toBeVisible();
			await expect(nested(scene, "Other")).toBeHidden();
		},
		async CLOSE_SYNC(scene) {
			await section(scene, "Sync").locator(".drop-icon").first().click();
			await expect(nested(scene, "Sync")).toBeHidden();
		},
		async OPEN_MENU(scene) {
			await scene.page.locator(".body-sidebar .sidebar-header").click();
			await expect(scene.page.locator(".es-menu").getByText("Edit Sidebar")).toBeVisible();
		},
		async HOVER_APPS(scene) {
			await scene.page.locator(".es-menu").getByRole("menuitem", { name: "Apps" }).hover();
			await expect(scene.page.locator(".es-menu").getByText("All apps")).toBeVisible();
		},
		async NARROW(scene) {
			await scene.page.setViewportSize({ width: 390, height: 844 });
			await expect(scene.page.locator(".body-sidebar .sidebar-header")).toBeHidden();
			await expect(scene.page.getByRole("link", { name: "Profile" })).toBeVisible();
		},
		async OPEN_NAV(scene) {
			await scene.page.locator(".es-breadcrumbs__item:visible").first().click();
			await expect(scene.page.locator(".es-bottom-sheet").getByText("Reconciliation")).toBeVisible();
		},
	},
});
