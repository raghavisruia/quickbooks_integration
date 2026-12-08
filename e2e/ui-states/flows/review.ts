import { expect, type Page } from "@playwright/test";
import { setup } from "xstate";
import { defineFlow } from "../flow";
import type { Hold, Scene } from "../scene";

type Event =
	| { type: "LOADS" }
	| { type: "FAILS" }
	| { type: "RETRY" }
	| { type: "OPEN_CATEGORY" }
	| { type: "CATEGORY_CLOSES" }
	| { type: "ALL_CLOSE" }
	| { type: "OPEN_MORE" }
	| { type: "PICK_LINK" }
	| { type: "PICK_IGNORE" }
	| { type: "CANCEL" }
	| { type: "CONFLICT_ARRIVES" }
	| { type: "PRESS_KEEP_QBO" }
	| { type: "PRESS_TRY_AGAIN" }
	| { type: "BULK_WITHOUT_TICKS" }
	| { type: "TICK_TWO" }
	| { type: "BULK_IGNORE" }
	| { type: "BULK_RETRY" }
	| { type: "NARROW_TO_PHONE" }
	| { type: "OPEN_MORE_ON_PHONE" }
	| { type: "OPEN_ITEM_FORM" }
	| { type: "OPEN_IN_REVIEW" };

const ROUTE = "/desk/quickbooks-review";
const GET_REVIEW = "**/api/method/quickbooks_integration.*quickbooks_review.get_review*";
// The inbound invoice with every action: Try again, then Post as Journal Entry, Link and Ignore in "⋯".
const FULL_ROW = "QBV-00028";
const holds = new WeakMap<Scene, Hold>();

type Review = { counts: Record<string, number>; rows: Record<string, unknown>[]; total: number; category: string };

/** Answers get_review from the real body, changed by `shape`. Later reads are shaped too. */
async function shapeReview(page: Page, shape: (body: Review) => Review): Promise<void> {
	await page.route(GET_REVIEW, async (route) => {
		const response = await route.fetch();
		const json = await response.json();
		await route.fulfill({ response, json: { ...json, message: shape(json.message) } });
	});
}

async function refresh(page: Page): Promise<void> {
	await page.locator(".page-actions").getByRole("button", { name: "Refresh" }).click();
}

const rowOf = (page: Page, name: string) => page.locator(`.dt-row:has([data-name="${name}"])`);

const machine = setup({ types: { events: {} as Event } }).createMachine({
	id: "review",
	initial: "skeleton",
	states: {
		skeleton: {
			meta: { description: "The first read is in flight: a skeleton tab bar and table rows." },
			on: { LOADS: "list", FAILS: "failed" },
		},
		failed: {
			meta: { description: "The read failed: \"The review items did not load\", the server's reason and Try again." },
			on: { RETRY: "list" },
		},
		list: {
			meta: {
				description:
					"The open review items: the unsynced-fields alert, a tab for each category with items, the bulk buttons, and one row for each item with its first action and a \"⋯\" menu.",
			},
			on: {
				OPEN_CATEGORY: "category",
				ALL_CLOSE: "empty",
				OPEN_MORE: "moreMenu",
				CONFLICT_ARRIVES: "conflict",
				PRESS_TRY_AGAIN: "actionRunning",
				BULK_WITHOUT_TICKS: "selectFirst",
				TICK_TWO: "ticked",
				NARROW_TO_PHONE: "phone",
				OPEN_ITEM_FORM: "itemForm",
			},
		},
		category: {
			meta: { description: "The \"Changed after posting\" tab: only the two held edits." },
			on: { CATEGORY_CLOSES: "categoryEmpty" },
		},
		categoryEmpty: {
			meta: {
				description:
					"Shaped: the last item of the open tab closed elsewhere. The tab stays with 0, and the page says \"Nothing left in Changed after posting\" with Show all items.",
			},
		},
		empty: {
			meta: {
				description: "Shaped: no open item on the connection. \"Nothing needs review\" with a link to the QuickBooks Sync page.",
			},
		},
		moreMenu: {
			meta: { description: "The \"⋯\" menu of the inbound invoice row: the actions after its first one." },
			on: { PICK_LINK: "linkDialog", PICK_IGNORE: "ignoreDialog" },
		},
		linkDialog: {
			meta: {
				description:
					"Link to an existing document: a Document Type limited to what the server accepts, and a Document of the company. Cancelled before Link.",
			},
			on: { CANCEL: "list" },
		},
		ignoreDialog: {
			meta: { description: "Ignore with a reason: the reason is required and the text says what ignoring does. Cancelled before Ignore." },
			on: { CANCEL: "list" },
		},
		conflict: {
			meta: {
				description:
					"Shaped: one row is \"Changed on both sides\" (no such item on this site), so its first action is Keep QuickBooks and Keep ERPNext is in \"⋯\".",
			},
			on: { PRESS_KEEP_QBO: "keepConfirm" },
		},
		keepConfirm: {
			meta: { description: "Keep QuickBooks asks first: the QuickBooks version replaces the ERPNext change. Cancelled before Yes." },
			on: { CANCEL: "conflict" },
		},
		actionRunning: {
			meta: {
				transient: true,
				description:
					"Try again and Post as Journal Entry run at once with no dialog; the row button is disabled while the write runs. Not captured: the capture never sends a write.",
			},
		},
		selectFirst: {
			meta: { description: "A bulk button pressed with no row ticked: the warning toast \"Select one or more items first.\"" },
		},
		ticked: {
			meta: { description: "Two rows ticked; the bulk buttons stay where they always are, above the rows." },
			on: { BULK_IGNORE: "bulkIgnoreDialog", BULK_RETRY: "bulkRetryDialog" },
		},
		bulkIgnoreDialog: {
			meta: { description: "Ignore 2 items: one reason for both rows. Cancelled before Ignore." },
			on: { CANCEL: "ticked" },
		},
		bulkRetryDialog: {
			meta: {
				description:
					"Try selected again: only one of the two ticked rows takes it, so the title says 1 item and the text says the other one is skipped. Cancelled before Try again.",
			},
			on: { CANCEL: "ticked" },
		},
		phone: {
			meta: { description: "At 390 x 844 the table does not fit, so each item is a card with a tick, the totals and its actions." },
			on: { OPEN_MORE_ON_PHONE: "phoneMoreSheet" },
		},
		phoneMoreSheet: {
			meta: { description: "On a phone the \"⋯\" menu opens as a bottom sheet titled with the record." },
		},
		itemForm: {
			meta: { description: "The form of one review item: read only, no Save, and \"Open in QuickBooks Review\" while it is open." },
			on: { OPEN_IN_REVIEW: "oneItem" },
		},
		oneItem: {
			meta: { description: "The Review page opened from the form: one item, a note that says so, and Show all items." },
		},
	},
});

async function openMore(scene: Scene): Promise<void> {
	await rowOf(scene.page, FULL_ROW).locator(".qbs-review-more").click();
	await expect(scene.page.getByRole("menuitem", { name: "Link…" })).toBeVisible();
}

async function cancelDialog(scene: Scene): Promise<void> {
	const dialog = scene.page.locator(".modal.show");
	const cancel = dialog.getByRole("button", { name: /^(Cancel|No)$/ });
	if (await cancel.count()) await cancel.first().click();
	else await dialog.locator(".btn-modal-close").click();
	await expect(scene.page.locator(".modal.show")).toHaveCount(0);
}

export default defineFlow<Event>({
	id: "review",
	title: "Review page",
	source:
		"page/quickbooks_review/quickbooks_review.js: refresh(), render_loading(), render_error(), render_rows() and render_cards(), empty_state(); quickbooks_review_dialogs.js: link(), ignore(), bulk(), confirm_retry(), confirm_keep(); page/quickbooks_review/quickbooks_review.py: get_review(); engine/review_actions.py: actions_of()",
	machine,
	async enter(scene) {
		holds.set(scene, await scene.hold(GET_REVIEW));
		await scene.goto(ROUTE);
		await expect(scene.page.locator(".qbs-review-skeleton-table")).toBeVisible();
	},
	events: {
		async LOADS(scene) {
			await holds.get(scene)!.release();
			await expect(scene.page.locator(".qbs-review-skeleton-table")).toHaveCount(0);
			await expect(rowOf(scene.page, FULL_ROW)).toBeVisible();
		},
		async FAILS(scene) {
			await holds.get(scene)!.abort();
			await expect(scene.page.getByText("The review items did not load")).toBeVisible();
		},
		async RETRY(scene) {
			await holds.get(scene)!.release();
			await scene.page.getByRole("button", { name: "Try again" }).click();
			await expect(rowOf(scene.page, FULL_ROW)).toBeVisible();
		},
		async OPEN_CATEGORY(scene) {
			await scene.page.locator(".qbs-review-tabs").getByRole("radio", { name: /Changed after posting/ }).click();
			await expect(rowOf(scene.page, FULL_ROW)).toHaveCount(0);
			await expect(scene.page.locator(".qbs-review-table .dt-scrollable .dt-row")).toHaveCount(2);
		},
		async CATEGORY_CLOSES(scene) {
			await shapeReview(scene.page, (body) => {
				const counts = { ...body.counts, All: body.counts.All - (body.counts[body.category] ?? 0), [body.category]: 0 };
				return { ...body, counts, rows: [], total: 0 };
			});
			await refresh(scene.page);
			await expect(scene.page.getByText("Nothing left in Changed after posting")).toBeVisible();
		},
		async ALL_CLOSE(scene) {
			await shapeReview(scene.page, (body) => ({
				...body,
				counts: Object.fromEntries(Object.keys(body.counts).map((key) => [key, 0])),
				rows: [],
				total: 0,
			}));
			await refresh(scene.page);
			await expect(scene.page.getByText("Nothing needs review")).toBeVisible();
		},
		async OPEN_MORE(scene) {
			await openMore(scene);
		},
		async PICK_LINK(scene) {
			await scene.page.getByRole("menuitem", { name: "Link…" }).click();
			await expect(scene.page.locator(".modal.show").getByText("Document Type")).toBeVisible();
		},
		async PICK_IGNORE(scene) {
			await scene.page.getByRole("menuitem", { name: "Ignore…" }).click();
			await expect(scene.page.locator(".modal.show").getByText("Ignore with a reason")).toBeVisible();
		},
		async CANCEL(scene) {
			await cancelDialog(scene);
		},
		async CONFLICT_ARRIVES(scene) {
			await shapeReview(scene.page, (body) => {
				const rows = body.rows.map((row) =>
					row.name === "QBV-00041"
						? {
								...row,
								category: "Conflict",
								summary: "The invoice changed in QuickBooks and in ERPNext since the last sync, so keep one version.",
								actions: ["Keep QuickBooks", "Keep ERPNext"],
							}
						: row,
				);
				const counts = { ...body.counts, "Edit Held": body.counts["Edit Held"] - 1, Conflict: 1 };
				return { ...body, rows, counts };
			});
			await refresh(scene.page);
			await expect(rowOf(scene.page, "QBV-00041").getByRole("button", { name: "Keep QuickBooks" })).toBeVisible();
		},
		async PRESS_KEEP_QBO(scene) {
			await rowOf(scene.page, "QBV-00041").getByRole("button", { name: "Keep QuickBooks" }).click();
			await expect(scene.page.locator(".modal.show").getByText(/Keep the QuickBooks version/)).toBeVisible();
		},
		async PRESS_TRY_AGAIN() {
			// The press would send the write; the state is named, not reached.
		},
		async BULK_WITHOUT_TICKS(scene) {
			await scene.page.locator(".qbs-review-bar").getByRole("button", { name: "Ignore selected" }).click();
			await expect(scene.page.getByText("Select one or more items first.")).toBeVisible();
		},
		async TICK_TWO(scene) {
			for (const name of ["QBV-00085", "QBV-00041"]) {
				await rowOf(scene.page, name).locator(".dt-cell--col-0 input[type=checkbox]").check();
			}
			await expect(scene.page.locator(".dt-scrollable input[type=checkbox]:checked")).toHaveCount(2);
		},
		async BULK_IGNORE(scene) {
			await scene.page.locator(".qbs-review-bar").getByRole("button", { name: "Ignore selected" }).click();
			await expect(scene.page.locator(".modal.show").getByText("Ignore 2 items")).toBeVisible();
		},
		async BULK_RETRY(scene) {
			await scene.page.locator(".qbs-review-bar").getByRole("button", { name: "Try selected again" }).click();
			await expect(scene.page.locator(".modal.show").getByText("Try 1 item again")).toBeVisible();
		},
		async NARROW_TO_PHONE(scene) {
			await scene.page.setViewportSize({ width: 390, height: 844 });
			await expect(scene.page.locator(".qbs-review-card").first()).toBeVisible({ timeout: 5000 });
		},
		async OPEN_MORE_ON_PHONE(scene) {
			await scene.page.locator(`.qbs-review-card:has([data-name="${FULL_ROW}"]) .qbs-review-more`).click();
			await expect(scene.page.getByRole("dialog", { name: "Invoice #163" }).getByRole("button", { name: "Link…" })).toBeVisible();
		},
		async OPEN_ITEM_FORM(scene) {
			const name = await rowOf(scene.page, FULL_ROW).locator("[data-name]").first().getAttribute("data-name");
			await scene.goto(`/desk/quickbooks-review-item/${name}`);
			await expect(scene.page.getByRole("button", { name: "Open in QuickBooks Review" })).toBeVisible();
		},
		async OPEN_IN_REVIEW(scene) {
			await scene.page.getByRole("button", { name: "Open in QuickBooks Review" }).click();
			await expect(scene.page.getByText(`This page shows one review item: ${FULL_ROW}.`)).toBeVisible();
		},
	},
});
