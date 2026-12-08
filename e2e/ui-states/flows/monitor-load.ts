import { expect } from "@playwright/test";
import { setup } from "xstate";
import { defineFlow } from "../flow";
import type { Hold, Scene } from "../scene";

type Event = { type: "LOADS" } | { type: "FAILS" } | { type: "RETRY" };

const MONITOR = "**/api/method/quickbooks_integration.*get_monitor*";
const holds = new WeakMap<Scene, Hold>();

/**
 * The first read of the sync page. In the code: `refresh()`, `render_loading()`
 * and `render_error()` in quickbooks_sync_monitor.js, chosen by a request counter,
 * `this.data` and the `is-loading` class.
 */
const machine = setup({ types: { events: {} as Event } }).createMachine({
	id: "monitor-load",
	initial: "skeleton",
	states: {
		skeleton: {
			meta: { description: "The first read is in flight: skeleton cards, tabs and one page of rows." },
			on: { LOADS: "loaded", FAILS: "failed" },
		},
		failed: {
			meta: { description: "The read failed: the server message and Try again." },
			on: { RETRY: "loaded" },
		},
		loaded: {
			meta: { description: "The cards, the tabs and the first page of synced records." },
		},
	},
});

export default defineFlow<Event>({
	id: "monitor-load",
	title: "Sync page: first load",
	source: "page/quickbooks_sync_monitor/quickbooks_sync_monitor.js: refresh(), render_loading(), render_error()",
	machine,
	async enter(scene) {
		holds.set(scene, await scene.hold(MONITOR));
		await scene.goto("/desk/quickbooks-sync-monitor");
		await expect(scene.page.locator(".qbs-sync-skeleton-table")).toBeVisible();
	},
	events: {
		async LOADS(scene) {
			await holds.get(scene)!.release();
			await expect(scene.page.locator(".qbs-sync-skeleton-table")).toHaveCount(0);
			await expect(scene.page.locator(".dt-row").first()).toBeVisible();
		},
		async FAILS(scene) {
			await holds.get(scene)!.abort();
			await expect(scene.page.getByText("The page could not load")).toBeVisible();
		},
		async RETRY(scene) {
			await holds.get(scene)!.release();
			await scene.page.getByRole("button", { name: "Try again" }).click();
			await expect(scene.page.locator(".dt-row").first()).toBeVisible();
		},
	},
});
