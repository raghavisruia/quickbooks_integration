import { expect } from "@playwright/test";
import { setup } from "xstate";
import { defineFlow } from "../flow";
import type { Scene } from "../scene";

type Event =
	| { type: "OPEN_PROFILE_TAB" }
	| { type: "OPEN_MODE_TAB" }
	| { type: "OPEN_RULES_TAB" }
	| { type: "OPEN_MAPPING_TAB" }
	| { type: "OPEN_STATE_TAB" }
	| { type: "OPEN_ACTIONS" }
	| { type: "OPEN_TOKENS" }
	| { type: "PICK_DISCONNECT" }
	| { type: "EDIT_FIELD" }
	| { type: "PICK_TEST_UNSAVED" }
	| { type: "TOKENS_REMOVED" }
	| { type: "SIGN_IN_FAILED" }
	| { type: "ACCESS_REFUSED" }
	| { type: "PAUSED" }
	| { type: "OPEN_MENU" }
	| { type: "SETUP_UNFINISHED" }
	| { type: "NEW_FORM" };

const FORM = "/desk/quickbooks-connection/QBC-0001";
const GETDOC = "**/api/method/frappe.desk.form.load.getdoc*";
const HINTS = "**/api/method/run_doc_method*";

/**
 * The connection form. In the code: `intro_for()` picks the intro from `is_new()`, `status`,
 * `last_error`, `paused` and `setup_complete` in order; `add_buttons()` picks the QuickBooks
 * group from `status` and `paused`; `show_status()` maps `status` to the indicator.
 */
const machine = setup({ types: { events: {} as Event } }).createMachine({
	id: "connection",
	initial: "connected",
	states: {
		connected: {
			meta: { description: "A set-up, connected company: green Connected indicator, a green intro that links to the setup, and the Connection tab with the Intuit app keys, the redirect URI and the folded Tokens section." },
			on: {
				OPEN_PROFILE_TAB: "profileTab",
				OPEN_MODE_TAB: "modeTab",
				OPEN_RULES_TAB: "rulesTab",
				OPEN_MAPPING_TAB: "mappingTab",
				OPEN_STATE_TAB: "stateTab",
				OPEN_ACTIONS: "actionsMenu",
				OPEN_TOKENS: "tokensOpen",
				EDIT_FIELD: "unsaved",
				TOKENS_REMOVED: "notConnected",
				SIGN_IN_FAILED: "signInFailed",
				ACCESS_REFUSED: "reconnectNeeded",
				PAUSED: "paused",
				SETUP_UNFINISHED: "setupUnfinished",
				NEW_FORM: "newForm",
			},
		},
		profileTab: {
			meta: { description: "The Company Profile tab: the QuickBooks company facts, and the features QuickBooks reports as green (on) and gray (off) badges." },
		},
		modeTab: {
			meta: { description: "The Mode tab: the sync mode, Paused, the dates, and the setup progress fields." },
		},
		rulesTab: {
			meta: { description: "The Sync Rules tab: the conflict and edit rules, the poll interval, the call budget and attachments." },
		},
		mappingTab: {
			meta: { description: "The Mapping Defaults tab: the warehouse, groups, class and location targets and the opening account." },
		},
		stateTab: {
			meta: { description: "The State tab: the change cursor, the last poll, the calls used this month and the last reconciliation." },
		},
		tokensOpen: {
			meta: { description: "The Tokens section is open (the section only): the realm ID, when each token expires and when the company connected; the token fields themselves stay hidden." },
		},
		actionsMenu: {
			meta: { description: "The QuickBooks menu is open: Reconnect, Test Connection, Pause, Sync Now and Disconnect." },
			on: { PICK_DISCONNECT: "disconnectConfirm" },
		},
		disconnectConfirm: {
			meta: { description: "Disconnect asks first: the stored sign-in is removed and sync stops (not confirmed here)." },
		},
		unsaved: {
			meta: { description: "A field is changed and not saved: the form shows Not Saved, and Save takes the place of the indicator." },
			on: { PICK_TEST_UNSAVED: "unsavedRefused" },
		},
		unsavedRefused: {
			meta: { description: "An action on a form with unsaved changes: the dialog asks the user to save first, and nothing runs." },
		},
		notConnected: {
			meta: { description: "Shaped: the tokens are removed. Gray Not Connected indicator, a blue intro with Connect to QuickBooks, and no token times." },
			on: { OPEN_MENU: "notConnectedMenu" },
		},
		notConnectedMenu: {
			meta: { description: "Shaped, not connected: the QuickBooks menu offers Connect to QuickBooks and no Disconnect." },
		},
		signInFailed: {
			meta: { description: "Shaped: the last sign-in failed. The intro shows the reason in orange with Connect again." },
		},
		reconnectNeeded: {
			meta: { description: "Shaped: QuickBooks refused the stored sign-in. Red indicator and a red intro with Connect again." },
		},
		paused: {
			meta: { description: "Shaped: the connection is paused. The intro says no job runs and points to QuickBooks > Resume. The indicator still says Connected." },
			on: { OPEN_MENU: "pausedMenu" },
		},
		pausedMenu: {
			meta: { description: "Shaped, paused: the QuickBooks menu offers Resume in place of Pause." },
		},
		setupUnfinished: {
			meta: { description: "Shaped: the guided setup is not finished. A blue intro links to Continue the guided setup." },
		},
		newForm: {
			meta: { description: "A new connection (not saved): the intro sends the user to the guided setup, and the QuickBooks menu is absent." },
		},
	},
});

/** Opens the form with the getdoc body changed by `change`. */
async function openShaped(scene: Scene, change: (doc: Record<string, unknown>) => void): Promise<void> {
	await scene.page.route(GETDOC, async (route) => {
		const response = await route.fetch();
		const body = await response.json();
		change(body.docs[0]);
		await route.fulfill({ response, json: body });
	});
	await scene.goto(FORM);
	await expect(scene.page.locator(".form-layout")).toBeVisible();
}

async function openTab(scene: Scene, label: string, marker: string): Promise<void> {
	await scene.page.locator(".form-tabs .nav-link", { hasText: label }).click();
	await expect(scene.page.getByText(marker, { exact: true }).first()).toBeVisible();
}

const intro = (scene: Scene) => scene.page.locator(".form-message");

export default defineFlow<Event>({
	id: "connection",
	title: "QuickBooks Connection form",
	source: "doctype/quickbooks_connection/quickbooks_connection.js: intro_for(), add_buttons(), show_status(), features_html()",
	machine,
	async enter(scene) {
		// The secret hints come from a doc method that the read-only guard refuses; the form gets
		// two made-up hints instead, so it shows what a writer sees.
		await scene.page.route(HINTS, async (route) => {
			if (!route.request().postData()?.includes("get_secret_hints")) return route.fallback();
			await route.fulfill({ json: { message: { client_secret: "****k3Qa", webhook_verifier_token: null } } });
		});
		await scene.goto(FORM);
		// The first desk load of a run can be slow while other captures run beside it.
		await expect(intro(scene)).toContainText("QuickBooks Integration is set up.", { timeout: 45_000 });
		await expect(scene.page.getByText("Stored value ends with k3Qa.")).toBeVisible();
	},
	events: {
		OPEN_PROFILE_TAB: (scene) => openTab(scene, "Company Profile", "Enabled QuickBooks Features"),
		OPEN_MODE_TAB: (scene) => openTab(scene, "Mode", "Cutover Date"),
		OPEN_RULES_TAB: (scene) => openTab(scene, "Sync Rules", "Conflict Rule"),
		OPEN_MAPPING_TAB: (scene) => openTab(scene, "Mapping Defaults", "Default Warehouse"),
		OPEN_STATE_TAB: (scene) => openTab(scene, "State", "Last Successful Poll"),
		async OPEN_ACTIONS(scene) {
			await scene.page.getByRole("button", { name: "QuickBooks", exact: true }).click();
			await expect(scene.page.getByRole("menuitem", { name: "Disconnect" })).toBeVisible();
		},
		async OPEN_TOKENS(scene) {
			await scene.page.locator(".section-head", { hasText: "Tokens" }).click();
			await expect(scene.page.getByText("Refresh Token Expires At", { exact: true })).toBeVisible();
		},
		async OPEN_MENU(scene) {
			await scene.page.getByRole("button", { name: "QuickBooks", exact: true }).click();
			await expect(scene.page.getByRole("menuitem", { name: "Sync Now" })).toBeVisible();
		},
		async PICK_DISCONNECT(scene) {
			await scene.page.getByRole("menuitem", { name: "Disconnect" }).click();
			await expect(scene.page.locator(".modal.show").getByText("Disconnect from QuickBooks?")).toBeVisible();
		},
		async EDIT_FIELD(scene) {
			await openTab(scene, "Sync Rules", "Conflict Rule");
			await scene.page.locator('input[data-fieldname="poll_interval_minutes"]').fill("10");
			await scene.page.locator('input[data-fieldname="poll_interval_minutes"]').blur();
			await expect(scene.page.getByText("Not Saved", { exact: true })).toBeVisible();
		},
		async PICK_TEST_UNSAVED(scene) {
			await scene.page.getByRole("button", { name: "QuickBooks", exact: true }).click();
			await scene.page.getByRole("menuitem", { name: "Test Connection" }).click();
			await expect(scene.page.locator(".modal.show").getByText("The form has unsaved changes")).toBeVisible();
		},
		async TOKENS_REMOVED(scene) {
			await openShaped(scene, (doc) => {
				doc.status = "Not Connected";
				doc.last_error = null;
				for (const field of ["access_token_expires_at", "refresh_token_expires_at", "connected_on"]) doc[field] = null;
			});
			await expect(intro(scene)).toContainText("This connection is not connected to QuickBooks.");
		},
		async SIGN_IN_FAILED(scene) {
			await openShaped(scene, (doc) => {
				doc.status = "Not Connected";
				doc.last_error = "Intuit did not accept the sign-in: the redirect URI of the Intuit app does not match.";
			});
			await expect(intro(scene)).toContainText("Intuit did not accept the sign-in");
		},
		async ACCESS_REFUSED(scene) {
			await openShaped(scene, (doc) => {
				doc.status = "Reconnect Needed";
			});
			await expect(intro(scene)).toContainText("QuickBooks refused the stored sign-in");
		},
		async PAUSED(scene) {
			await openShaped(scene, (doc) => {
				doc.paused = 1;
			});
			await expect(intro(scene)).toContainText("This connection is paused");
		},
		async SETUP_UNFINISHED(scene) {
			await openShaped(scene, (doc) => {
				doc.setup_complete = 0;
			});
			await expect(intro(scene)).toContainText("The guided setup of this connection is not finished.");
		},
		async NEW_FORM(scene) {
			await scene.goto("/desk/quickbooks-connection/new");
			await expect(intro(scene)).toContainText("Add a QuickBooks company in the guided setup.");
		},
	},
	// The Activity below the Tokens section quotes old field values, so this state shows the section only.
	frame(scene, state) {
		if (state !== "tokensOpen") return null;
		return scene.page.locator(".form-section", { has: scene.page.locator(".section-head", { hasText: "Tokens" }) });
	},
});
