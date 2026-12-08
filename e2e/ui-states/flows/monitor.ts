import { expect } from "@playwright/test";
import { setup } from "xstate";
import { defineFlow } from "../flow";
import type { Hold, Scene } from "../scene";
import { MONITOR, shapeFailedRows, shapeNoConnection, shapePaused } from "./monitor-shape";

type Event =
	| { type: "OPEN_FAILED_TAB" }
	| { type: "TAB_LOADS" }
	| { type: "OPEN_IN_REVIEW_TAB" }
	| { type: "OPEN_QUEUED_TAB" }
	| { type: "OPEN_SYNCED_TAB" }
	| { type: "OPEN_EXCLUDED_TAB" }
	| { type: "HOVER_EXPORT" }
	| { type: "PICK_TYPE" }
	| { type: "PICK_UNUSED_TYPE" }
	| { type: "HOVER_RETRY" }
	| { type: "TICK_TWO" }
	| { type: "HOVER_EXCLUDED" }
	| { type: "HOVER_CANCELLED" }
	| { type: "HOVER_IN_REVIEW" }
	| { type: "OPEN_MENU" }
	| { type: "ROWS_FAIL" }
	| { type: "TICK_FAILED" }
	| { type: "PRESS_RETRY" }
	| { type: "SYNC_PAUSED" }
	| { type: "CONNECTION_GONE" }
	| { type: "NARROW_TO_PHONE" }
	| { type: "SCROLL_TO_ROWS" };

const PAGE = "/desk/quickbooks-sync-monitor";
const holds = new WeakMap<Scene, Hold>();

/**
 * The loaded sync page. In the code: `this.tab`, the filter controls, `this.data` and the
 * DataTable's ticked rows in quickbooks_sync_monitor.js, read by render_rows(),
 * render_empty_rows(), update_selection() and render_export_block().
 */
const machine = setup({ types: { events: {} as Event } }).createMachine({
	id: "monitor",
	initial: "loaded",
	states: {
		loaded: {
			meta: { description: "The All tab: the stat cards, the tabs with their counts and the first 20 records." },
			on: {
				OPEN_FAILED_TAB: "tabLoading",
				OPEN_IN_REVIEW_TAB: "inReview",
				OPEN_QUEUED_TAB: "queuedEmpty",
				OPEN_SYNCED_TAB: "synced",
				OPEN_EXCLUDED_TAB: "excluded",
				PICK_TYPE: "filtered",
				HOVER_RETRY: "retryBlocked",
				TICK_TWO: "tickedNotRetryable",
				HOVER_EXCLUDED: "excludedCard",
				HOVER_CANCELLED: "cancelledCard",
				OPEN_MENU: "menu",
				ROWS_FAIL: "failedRows",
				SYNC_PAUSED: "paused",
				CONNECTION_GONE: "noConnection",
				NARROW_TO_PHONE: "phone",
			},
		},
		tabLoading: {
			meta: { description: "Failed is pressed and its read is in flight: the All rows and cards stay on screen, dimmed." },
			on: { TAB_LOADS: "failedEmpty" },
		},
		failedEmpty: {
			meta: { description: "The Failed tab with no rows: \"Nothing failed\" and Show all records; no ticks, no Retry." },
			on: { HOVER_EXPORT: "exportBlocked" },
		},
		exportBlocked: {
			meta: { description: "Export on an empty tab is greyed; its tooltip says there is nothing here to export." },
		},
		inReview: {
			meta: { description: "The In review tab: the five records that wait for a decision, with no ticks and no Retry." },
			on: { HOVER_IN_REVIEW: "inReviewCard" },
		},
		queuedEmpty: {
			meta: { description: "The Queued tab with no rows and no filters: \"No records here\", which blames the filters." },
		},
		synced: {
			meta: { description: "The Synced tab: the records that are in step with QuickBooks." },
		},
		excluded: {
			meta: { description: "The Excluded tab: records left out of the sync, deleted or cancelled ones among them." },
		},
		filtered: {
			meta: { description: "The Type filter is Bill: the cards, the tab counts and the rows count only bills." },
			on: { PICK_UNUSED_TYPE: "filterNoMatch" },
		},
		filterNoMatch: {
			meta: { description: "The Type filter is Location, which no record has: \"No records here\" with Show all records." },
		},
		retryBlocked: {
			meta: { description: "No row is ticked: Retry is greyed and its tooltip says no record failed, so there is nothing to retry." },
		},
		tickedNotRetryable: {
			meta: { description: "Two synced rows are ticked: \"2 selected\", and Retry stays greyed because only a failed record can be tried again." },
		},
		excludedCard: {
			meta: { description: "The hover card of an Excluded row: the reason, the activity log and Open in QuickBooks." },
		},
		cancelledCard: {
			meta: { description: "The hover card of a Cancelled row: why the record left the sync, with its links." },
		},
		inReviewCard: {
			meta: { description: "The hover card of an In review row: what waits for a decision, with Open the review item first." },
		},
		menu: {
			meta: { description: "The page menu is open: Refresh, Export and the lists behind the page." },
		},
		failedRows: {
			meta: { description: "Shaped: three records failed. The Failed card is red with 3 and the rows show a red Failed badge." },
			on: { OPEN_FAILED_TAB: "failedTab" },
		},
		failedTab: {
			meta: { description: "Shaped: the Failed tab lists the three failed records, each with a tick box." },
			on: { TICK_FAILED: "retryReady" },
		},
		retryReady: {
			meta: { description: "Shaped: two failed rows are ticked; \"2 selected\" and Retry is enabled." },
			on: { PRESS_RETRY: "retryConfirm" },
		},
		retryConfirm: {
			meta: { description: "Shaped: the confirm asks \"Retry 2 records with QuickBooks?\" before anything is sent." },
		},
		paused: {
			meta: { description: "Shaped: sync is paused. A yellow alert over the filters says so, with Resume." },
		},
		noConnection: {
			meta: { description: "Shaped: the company has no QuickBooks connection. The page says so and offers Open QuickBooks Setup." },
		},
		phone: {
			meta: { description: "The loaded All tab at phone width (390 x 844): the five filters and the card groups stack and fill the first screen." },
			on: { SCROLL_TO_ROWS: "phoneRows" },
		},
		phoneRows: {
			meta: { description: "At phone width, scrolled down to the rows: the tabs scroll sideways and the table is wider than the screen." },
		},
	},
});

const tab = (scene: Scene, label: string) => scene.page.locator(".qbs-sync-tabs").getByRole("radio", { name: new RegExp(`^${label}`) });
const retry = (scene: Scene) => scene.page.locator(".qbs-sync-actions .es-button");
const tooltip = (scene: Scene, text: string) => scene.page.locator(".es-tooltip").filter({ hasText: text });
const tick = (scene: Scene, row: number) => scene.page.locator(`.dt-scrollable .dt-row[data-row-index="${row}"] input[type="checkbox"]`);
const hoverCard = (scene: Scene) => scene.page.locator(".es-hover-card:visible");

async function openTab(scene: Scene, label: string): Promise<void> {
	await tab(scene, label).click();
	await expect(tab(scene, label)).toHaveAttribute("aria-checked", "true");
	await expect(scene.page.locator(".qbs-sync.is-loading")).toHaveCount(0);
}

async function pickType(scene: Scene, value: string): Promise<void> {
	await scene.page.locator('.qbs-sync-filters select[data-fieldname="record_type"]').selectOption(value);
	await expect(scene.page.locator(".qbs-sync.is-loading")).toHaveCount(0);
}

async function hoverStatus(scene: Scene, row: number, label: string, text: string): Promise<void> {
	const cell = scene.page.locator(`.qbs-sync-status[data-row="${row}"]`);
	await expect(cell).toContainText(label);
	await cell.hover();
	await expect(hoverCard(scene)).toContainText(text);
}

/** Reads the page again from the head's refresh icon, so a shaped response draws. */
async function refresh(scene: Scene): Promise<void> {
	await scene.page.locator(".qbs-sync-head .es-button").first().click();
	// Off the icon, so its tooltip does not cover the head in the screenshot.
	await scene.page.mouse.move(700, 24);
}

export default defineFlow<Event>({
	id: "monitor",
	title: "Sync page: tabs, filters and actions",
	source:
		"page/quickbooks_sync_monitor/quickbooks_sync_monitor.js: select_tab(), render_rows(), render_empty_rows(), update_selection(), render_export_block(), status_card(), retry(); engine/monitor_rows.py: decorate(), not_sent()",
	machine,
	async enter(scene) {
		await scene.goto(PAGE);
		await expect(scene.page.locator(".dt-scrollable .dt-row").first()).toBeVisible();
		await expect(tab(scene, "All")).toHaveAttribute("aria-checked", "true");
		await expect(scene.page.locator(".qbs-sync-checked")).toContainText(/Checked|Not checked/);
	},
	events: {
		async OPEN_FAILED_TAB(scene) {
			const shaped = await scene.page.locator(".qbs-sync-status").filter({ hasText: "Failed" }).count();
			if (shaped) {
				await openTab(scene, "Failed");
				await expect(scene.page.locator(".dt-scrollable .dt-row")).toHaveCount(3);
				return;
			}
			holds.set(scene, await scene.hold(MONITOR));
			await tab(scene, "Failed").click();
			await expect(scene.page.locator(".qbs-sync.is-loading")).toHaveCount(1);
			await expect(scene.page.locator(".dt-scrollable .dt-row").first()).toBeVisible();
		},
		async TAB_LOADS(scene) {
			await holds.get(scene)!.release();
			await expect(scene.page.getByText("Nothing failed")).toBeVisible();
			await expect(scene.page.locator(".qbs-sync.is-loading")).toHaveCount(0);
		},
		async OPEN_IN_REVIEW_TAB(scene) {
			await openTab(scene, "In review");
			await expect(scene.page.locator(".dt-scrollable .dt-row")).toHaveCount(5);
		},
		async OPEN_QUEUED_TAB(scene) {
			await openTab(scene, "Queued");
			await expect(scene.page.getByText("No records here")).toBeVisible();
		},
		async OPEN_SYNCED_TAB(scene) {
			await openTab(scene, "Synced");
			await expect(scene.page.locator(".qbs-sync-status").filter({ hasNotText: "Synced" })).toHaveCount(0);
		},
		async OPEN_EXCLUDED_TAB(scene) {
			await openTab(scene, "Excluded");
			await expect(scene.page.locator(".qbs-sync-status").filter({ hasText: "Synced" })).toHaveCount(0);
		},
		async HOVER_EXPORT(scene) {
			await scene.page.locator(".qbs-sync-head .es-button", { hasText: "Export" }).hover();
			await expect(tooltip(scene, "There is nothing here to export.")).toBeVisible();
		},
		async PICK_TYPE(scene) {
			await pickType(scene, "Bill");
			await expect(scene.page.locator(".dt-scrollable .dt-row")).toHaveCount(10);
		},
		async PICK_UNUSED_TYPE(scene) {
			await pickType(scene, "Location");
			await expect(scene.page.getByText("No records here")).toBeVisible();
		},
		async HOVER_RETRY(scene) {
			await retry(scene).hover();
			await expect(tooltip(scene, "No record failed, so there is nothing to retry.")).toBeVisible();
		},
		async TICK_TWO(scene) {
			await tick(scene, 4).check();
			await tick(scene, 5).check();
			await expect(scene.page.locator(".qbs-sync-selected")).toHaveText("2 selected");
			await retry(scene).hover();
			await expect(tooltip(scene, "Only a failed record can be tried again.")).toBeVisible();
		},
		async HOVER_EXCLUDED(scene) {
			await hoverStatus(scene, 1, "Excluded", "Deleted in QuickBooks.");
		},
		async HOVER_CANCELLED(scene) {
			await hoverStatus(scene, 3, "Cancelled", "Voided in QuickBooks.");
		},
		async HOVER_IN_REVIEW(scene) {
			await hoverStatus(scene, 1, "In review", "Open the review item");
		},
		async OPEN_MENU(scene) {
			await scene.page.locator(".page-actions .menu-more-button").click();
			await expect(scene.page.getByText("Webhook Events", { exact: true }).locator("visible=true")).toBeVisible();
		},
		async ROWS_FAIL(scene) {
			await shapeFailedRows(scene);
			await refresh(scene);
			await expect(scene.page.locator(".qbs-sync-status").filter({ hasText: "Failed" })).toHaveCount(3);
			await expect(tab(scene, "Failed")).toContainText("3");
		},
		async TICK_FAILED(scene) {
			await tick(scene, 0).check();
			await tick(scene, 1).check();
			await expect(scene.page.locator(".qbs-sync-selected")).toHaveText("2 selected");
			await expect(retry(scene)).not.toHaveAttribute("aria-disabled", "true");
		},
		async PRESS_RETRY(scene) {
			await retry(scene).click();
			await expect(scene.page.locator(".modal.show").getByText("Retry 2 records with QuickBooks?")).toBeVisible();
		},
		async SYNC_PAUSED(scene) {
			await shapePaused(scene);
			await refresh(scene);
			await expect(scene.page.locator(".qbs-sync-alerts")).toContainText("Sync is paused.");
		},
		async CONNECTION_GONE(scene) {
			await shapeNoConnection(scene);
			await refresh(scene);
			await expect(scene.page.getByText("has no QuickBooks connection")).toBeVisible();
		},
		async NARROW_TO_PHONE(scene) {
			await scene.page.setViewportSize({ width: 390, height: 844 });
			await expect(scene.page.locator(".qbs-sync-filter").first()).toHaveCSS("width", /^3\d\d/);
			await expect(scene.page.locator(".dt-scrollable .dt-row").first()).toBeVisible();
		},
		async SCROLL_TO_ROWS(scene) {
			await scene.page.locator(".qbs-sync-tabbar").evaluate((el) => el.scrollIntoView({ block: "start" }));
			await expect(scene.page.locator(".dt-scrollable .dt-row").first()).toBeInViewport();
		},
	},
	settle: {
		// The modal fades in.
		retryConfirm: (scene) => scene.page.waitForTimeout(400),
	},
});
