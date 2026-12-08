import { expect, type Page } from "@playwright/test";
import { setup } from "xstate";
import { defineFlow } from "../flow";
import type { Scene } from "../scene";

type Event =
	| { type: "HOVER_BADGE" }
	| { type: "OPEN_QUICKBOOKS_TAB" }
	| { type: "OPEN_IN_REVIEW_INVOICE" }
	| { type: "OPEN_CANCELLED_BILL" }
	| { type: "OPEN_DRAFT_BILL" }
	| { type: "OPEN_NEVER_SYNCED" }
	| { type: "RECORD_EXCLUDED" }
	| { type: "SYNC_FAILS" }
	| { type: "SYNC_FAILS_FOR_READER" }
	| { type: "READ_FAILS" }
	| { type: "OPEN_SUPPLIER" }
	| { type: "OPEN_ITEM" };

const SYNC_METHOD = "**/api/method/quickbooks_integration.api.document_sync.get_document_sync*";
// Real documents of the demo site, read from the Sync page data.
const SYNCED_INVOICE = "/desk/sales-invoice/1005";
const IN_REVIEW_INVOICE = "/desk/sales-invoice/ACC-SINV-2026-00005";
const CANCELLED_BILL = "/desk/purchase-invoice/ACC-PINV-2026-00008";
const DRAFT_BILL = "/desk/purchase-invoice/ACC-PINV-2026-00006";
const NEVER_SYNCED_INVOICE = "/desk/sales-invoice/ACC-SINV-2026-00003";
const SUPPLIER = "/desk/supplier/Arizona%20Dept.%20of%20Revenue";
const ITEM = "/desk/item/Concrete";

const row = (page: Page) => page.locator(".qbs-sync-row-section");
const badge = (page: Page) => row(page).locator(".es-badge, [class*=badge]").first();
const card = (page: Page) => page.locator(".es-hover-card");

/** Waits until the form is drawn and its sync read has answered. */
async function openForm(scene: Scene, path: string): Promise<void> {
	const answered = scene.page.waitForResponse((r) => r.url().includes("get_document_sync"), { timeout: 60_000 });
	await scene.goto(path);
	await answered;
	await expect(scene.page.locator(".form-sidebar .sidebar-meta-details").first()).toBeVisible();
}

/** Answers get_document_sync from the real body of the synced invoice, changed by `shape`. */
async function shapeSync(page: Page, shape: (sync: Record<string, unknown>) => Record<string, unknown>): Promise<void> {
	await page.route(SYNC_METHOD, async (route) => {
		const response = await route.fetch();
		const json = await response.json();
		await route.fulfill({ response, json: { ...json, message: shape(json.message) } });
	});
}

const FAILED = {
	label: "Failed",
	theme: "red",
	status: "Failed",
	last_synced: null,
	text: "QuickBooks refused the invoice: the customer Amy's Bird Sanctuary is inactive in QuickBooks.",
};

async function reload(scene: Scene): Promise<void> {
	await openForm(scene, SYNCED_INVOICE);
}

const machine = setup({ types: { events: {} as Event } }).createMachine({
	id: "form-badge",
	initial: "synced",
	states: {
		synced: {
			meta: { description: "Sales Invoice 1005: the sidebar row \"QuickBooks\" with a green Synced badge." },
			on: {
				HOVER_BADGE: "syncedCard",
				OPEN_QUICKBOOKS_TAB: "quickbooksTab",
				OPEN_IN_REVIEW_INVOICE: "inReview",
				OPEN_CANCELLED_BILL: "cancelled",
				OPEN_DRAFT_BILL: "submitToSync",
				OPEN_NEVER_SYNCED: "neverSynced",
				RECORD_EXCLUDED: "excluded",
				SYNC_FAILS: "failed",
				SYNC_FAILS_FOR_READER: "failedReader",
				READ_FAILS: "readFailed",
				OPEN_SUPPLIER: "supplier",
				OPEN_ITEM: "item",
			},
		},
		syncedCard: {
			meta: { description: "The hover card of a synced record: \"Synced {time}\", Open in QuickBooks and Activity log." },
		},
		quickbooksTab: {
			meta: { description: "The QuickBooks tab of the form: the connection, the QuickBooks ID as a link to QuickBooks, and the doc number." },
		},
		inReview: {
			meta: { description: "Sales Invoice ACC-SINV-2026-00005 is in review: an amber \"In review\" badge." },
			on: { HOVER_BADGE: "inReviewCard" },
		},
		inReviewCard: {
			meta: { description: "The hover card of a record in review: the cause, Open the review item, and Activity log." },
		},
		cancelled: {
			meta: { description: "Bill ACC-PINV-2026-00008 was cancelled and QuickBooks deleted it: a gray Cancelled badge." },
			on: { HOVER_BADGE: "cancelledCard" },
		},
		cancelledCard: {
			meta: { description: "The hover card of a cancelled record: what happened in QuickBooks, and its links." },
		},
		excluded: {
			meta: {
				description:
					"Shaped: the record is Excluded while the document is not cancelled (every Excluded row on this site belongs to a cancelled document). A gray Excluded badge.",
			},
			on: { HOVER_BADGE: "excludedCard" },
		},
		excludedCard: {
			meta: { description: "Shaped: the hover card of an excluded record: \"The app keeps this document out of QuickBooks.\"" },
		},
		submitToSync: {
			meta: { description: "Draft Bill ACC-PINV-2026-00006 in Two-way Sync: an amber \"Submit to sync\" badge." },
			on: { HOVER_BADGE: "submitToSyncCard" },
		},
		submitToSyncCard: {
			meta: { description: "The hover card of a draft: \"Submit this document to sync it with QuickBooks.\" and no links." },
		},
		neverSynced: {
			meta: {
				description:
					"Sales Invoice ACC-SINV-2026-00003 never synced (it was cancelled first): no QuickBooks row in the sidebar, though the form still has a QuickBooks tab.",
			},
		},
		failed: {
			meta: {
				description:
					"Shaped (no failed row on this site): a red Failed badge, and \"Retry QuickBooks Sync\" in the toolbar for a QuickBooks Manager.",
			},
			on: { HOVER_BADGE: "failedCard" },
		},
		failedCard: {
			meta: { description: "Shaped: the hover card of a failed record: the reason, Open in QuickBooks, Retry and Activity log." },
		},
		failedReader: {
			meta: {
				description:
					"Shaped: the same failure for a user who cannot write the connection: no toolbar button, and the card says a QuickBooks Manager can try it again.",
			},
		},
		readFailed: {
			meta: {
				description:
					"The status read failed (aborted): the form shows no QuickBooks row, the same as a document that never synced, and says nothing.",
			},
		},
		supplier: {
			meta: {
				description:
					"Supplier \"Arizona Dept. of Revenue\" is synced, but a party form gets no QuickBooks row: the script loads on transaction forms only.",
			},
		},
		item: {
			meta: { description: "Item \"Concrete\" is synced, and its form has no QuickBooks row either." },
		},
	},
});

async function hover(scene: Scene, text: RegExp | string): Promise<void> {
	await badge(scene.page).hover();
	await expect(card(scene.page).getByText(text).first()).toBeVisible();
}

export default defineFlow<Event>({
	id: "form-badge",
	title: "Sync status on ERPNext forms",
	source:
		"public/js/qbo_form_badge.js: render_sync_row(), sync_card(), status_text(), add_sync_buttons(); api/document_sync.py: document_status(), row_status(), row_links(); hooks.py: doctype_js",
	machine,
	async enter(scene) {
		await openForm(scene, SYNCED_INVOICE);
		await expect(badge(scene.page)).toHaveText("Synced");
	},
	events: {
		async HOVER_BADGE(scene) {
			const label = (await badge(scene.page).innerText()).trim();
			const expected: Record<string, RegExp | string> = {
				Synced: /^Synced /,
				"In review": "Open the review item →",
				Cancelled: /QuickBooks record is deleted|Cancelled/,
				Excluded: /keeps this document out/,
				"Submit to sync": /Submit this document/,
				Failed: "Retry →",
			};
			await hover(scene, expected[label] ?? /./);
		},
		async OPEN_QUICKBOOKS_TAB(scene) {
			await scene.page.locator(".form-tabs-list").getByRole("tab", { name: "QuickBooks" }).click();
			await expect(scene.page.locator('[data-fieldname="qbo_id"] a')).toBeVisible();
		},
		async OPEN_IN_REVIEW_INVOICE(scene) {
			await openForm(scene, IN_REVIEW_INVOICE);
			await expect(badge(scene.page)).toHaveText("In review");
		},
		async OPEN_CANCELLED_BILL(scene) {
			await openForm(scene, CANCELLED_BILL);
			await expect(badge(scene.page)).toHaveText("Cancelled");
		},
		async OPEN_DRAFT_BILL(scene) {
			await openForm(scene, DRAFT_BILL);
			await expect(badge(scene.page)).toHaveText("Submit to sync");
		},
		async OPEN_NEVER_SYNCED(scene) {
			await openForm(scene, NEVER_SYNCED_INVOICE);
			await expect(scene.page.locator(".form-sidebar").getByText("ACC-SINV-2026-00003", { exact: true }).first()).toBeVisible();
			await expect(row(scene.page)).toHaveCount(0);
		},
		async RECORD_EXCLUDED(scene) {
			await shapeSync(scene.page, (sync) => ({
				...sync,
				label: "Excluded",
				theme: "gray",
				status: "Excluded",
				last_synced: null,
				text: "The app keeps this document out of QuickBooks.",
			}));
			await reload(scene);
			await expect(badge(scene.page)).toHaveText("Excluded");
		},
		async SYNC_FAILS(scene) {
			await shapeSync(scene.page, (sync) => ({ ...sync, ...FAILED, can_retry: true }));
			await reload(scene);
			await expect(badge(scene.page)).toHaveText("Failed");
			await expect(scene.page.getByRole("button", { name: "Retry QuickBooks Sync" })).toBeVisible();
		},
		async SYNC_FAILS_FOR_READER(scene) {
			await shapeSync(scene.page, (sync) => ({ ...sync, ...FAILED, can_retry: false }));
			await reload(scene);
			await expect(badge(scene.page)).toHaveText("Failed");
			await hover(scene, /A QuickBooks Manager can try it again/);
			await expect(scene.page.getByRole("button", { name: "Retry QuickBooks Sync" })).toHaveCount(0);
		},
		async READ_FAILS(scene) {
			const hold = await scene.hold(SYNC_METHOD);
			await hold.abort();
			let refused = 0;
			scene.page.on("response", (r) => {
				if (r.url().includes("get_document_sync") && r.status() === 500) refused += 1;
			});
			await scene.goto(SYNCED_INVOICE);
			await expect.poll(() => refused, { timeout: 20_000 }).toBeGreaterThan(0);
			await expect(scene.page.locator(".form-sidebar .sidebar-meta-details").first()).toBeVisible();
			await scene.page.waitForTimeout(500);
			await expect(row(scene.page)).toHaveCount(0);
		},
		async OPEN_SUPPLIER(scene) {
			await scene.goto(SUPPLIER);
			await expect(scene.page.locator(".form-sidebar").getByText("Arizona Dept. of Revenue", { exact: true }).first()).toBeVisible();
			await expect(row(scene.page)).toHaveCount(0);
		},
		async OPEN_ITEM(scene) {
			await scene.goto(ITEM);
			await expect(scene.page.locator(".form-sidebar").getByText("Concrete", { exact: true }).first()).toBeVisible();
			await expect(row(scene.page)).toHaveCount(0);
		},
	},
});
