import { expect } from "@playwright/test";
import { setup } from "xstate";
import { defineFlow } from "../flow";
import type { Hold, Scene } from "../scene";

type Event =
	| { type: "LOADS" }
	| { type: "FAILS" }
	| { type: "NOT_CHECKED" }
	| { type: "FINDS_DIFFERENCE" }
	| { type: "COLLAPSE_CHECK" }
	| { type: "PICK_CHECK" }
	| { type: "PICK_EARLY_DATE" }
	| { type: "CLEAR_CONNECTION" };

const RUN = /frappe\.desk\.query_report\.run/;
const USER_SETTINGS = /frappe\.model\.utils\.user_settings\.save/;
const R1 = "Each list has the same number of records";
const R2 = "Each account has the same balance";

type Shape = "notChecked" | "difference";
const holds = new WeakMap<Scene, Hold>();
const shapes = new WeakMap<Scene, Shape>();

interface Row {
	label: string;
	is_check?: number;
	ok: number;
	result: string;
	qbo?: number;
	erpnext?: number;
	difference?: number;
}
interface Summary {
	label: string;
	value: unknown;
	indicator?: string;
}
interface RunMessage {
	result: Row[];
	message: string | null;
	report_summary: Summary[] | null;
}

/** The real answer, changed to say what the site's data does not have. */
function shape(message: RunMessage, kind: Shape): RunMessage {
	if (kind === "notChecked") {
		return {
			...message,
			result: [],
			report_summary: null,
			message:
				"The books are not checked yet. The check runs at the end of the migration, on the Move data step of QuickBooks Setup.",
		};
	}
	// One customer is missing in ERPNext: the list check differs, the other checks still match.
	const result = message.result.map((row) => ({ ...row }));
	const group = result.find((row) => row.is_check && row.label === R1);
	const customer = result.find((row) => !row.is_check && row.label === "Customer");
	if (group && customer) {
		Object.assign(group, { ok: 0, result: "Differs" });
		Object.assign(customer, { erpnext: (customer.qbo ?? 1) - 1, difference: 1, ok: 0, result: "Differs" });
	}
	const summary = (message.report_summary ?? []).map((card) => {
		if (card.label === "Checks that match") return { ...card, value: Number(card.value) - 1 };
		if (card.label === "Checks that differ") return { ...card, value: 1, indicator: "Red" };
		return card;
	});
	return { ...message, result, report_summary: summary };
}

/**
 * Opens the report. While another capture boots the desk at the same moment, the dev server
 * sometimes answers the page itself with "500 : There was an error building this page"; one more
 * load gets the report.
 */
async function openReport(scene: Scene): Promise<void> {
	const loading = scene.page.locator(".msg-box").getByText("Loading...");
	const broken = scene.page.getByText("There was an error building this page");
	for (let attempt = 0; attempt < 3; attempt++) {
		await scene.goto("/desk/query-report/QuickBooks Reconciliation");
		await expect(loading.or(broken)).toBeVisible();
		if (await loading.isVisible()) return;
	}
	await expect(loading).toBeVisible();
}

const rowsOf = (scene: Scene) => scene.page.locator(".report-wrapper .dt-scrollable");

/**
 * The QuickBooks Reconciliation query report: the last reconcile run of a connection as a tree of
 * checks. The desk's QueryReport decides the screen from `toggle_message`, `show_loading_screen`,
 * the summary and the datatable; the report adds onload (first connection), the server message for
 * an empty answer, and the group-row formatter.
 */
const machine = setup({ types: { events: {} as Event } }).createMachine({
	id: "reconciliation",
	initial: "loading",
	states: {
		loading: {
			meta: { description: "The report run is in flight: the filters, with Loading... where the table goes." },
			on: { LOADS: "loaded", FAILS: "failed", NOT_CHECKED: "notChecked", FINDS_DIFFERENCE: "checkDiffers" },
		},
		loaded: {
			meta: {
				description:
					"The first connection is filled in: Checked on, 9 checks that match, 0 that differ, and each check as a bold group row with its rows under it, all Match.",
			},
			on: {
				COLLAPSE_CHECK: "checkCollapsed",
				PICK_CHECK: "oneCheck",
				PICK_EARLY_DATE: "notCheckedByDate",
				CLEAR_CONNECTION: "noConnection",
			},
		},
		failed: {
			meta: {
				description:
					"Shaped: the run answers 500. The desk shows no error and no retry: Loading... stays under the filters.",
			},
		},
		notChecked: {
			meta: {
				description:
					"Shaped: the connection has no reconcile run yet, so no rows and the server's message on where the check runs.",
			},
		},
		checkDiffers: {
			meta: {
				description:
					"Shaped: one customer is missing in ERPNext. The list check and its Customer row show a red Differs, and Checks that differ is 1 in red.",
			},
		},
		checkCollapsed: {
			meta: { description: "The user collapsed the first check: its group row stays, its rows are hidden." },
		},
		oneCheck: {
			meta: {
				description:
					"The Check filter is on the account balances: that check and its Today run, and the summary counts only those two.",
			},
		},
		notCheckedByDate: {
			meta: {
				description:
					"An As-of date before the first check: no rows, and the message says to clear the date to see the last check.",
			},
		},
		noConnection: {
			meta: {
				description: "The user cleared the Connection filter: the report is empty and says nothing about why.",
			},
		},
	},
});

export default defineFlow<Event>({
	id: "reconciliation",
	title: "Reconciliation report",
	source:
		"report/quickbooks_reconciliation/quickbooks_reconciliation.js (onload, formatter, tree) and .py (execute, no_check_message, summary); reconcile/run.py; the desk's QueryReport.refresh()",
	machine,
	async enter(scene) {
		// The desk saves the last filters per user; the capture must not change them.
		await scene.page.route(USER_SETTINGS, (route) => route.fulfill({ json: { message: null } }));
		await scene.page.route(RUN, async (route) => {
			const kind = shapes.get(scene);
			if (!kind || !route.request().url().includes("QBC-")) return route.fallback();
			const response = await route.fetch();
			const body = await response.json();
			await route.fulfill({ response, json: { ...body, message: shape(body.message, kind) } });
		});
		holds.set(scene, await scene.hold(RUN));
		await openReport(scene);
	},
	events: {
		async LOADS(scene) {
			await holds.get(scene)!.release();
			await expect(scene.page.locator(".report-summary").getByText("Checks that match")).toBeVisible();
			await expect(rowsOf(scene).getByText(R1)).toBeVisible();
		},
		async FAILS(scene) {
			const failed = scene.page.waitForResponse((response) => RUN.test(response.url()) && response.status() === 500);
			await holds.get(scene)!.abort();
			await failed;
			await scene.page.waitForTimeout(2000);
			await expect(scene.page.locator(".msg-box").getByText("Loading...")).toBeVisible();
		},
		async NOT_CHECKED(scene) {
			shapes.set(scene, "notChecked");
			await holds.get(scene)!.release();
			await expect(scene.page.getByText("The books are not checked yet.")).toBeVisible();
		},
		async FINDS_DIFFERENCE(scene) {
			shapes.set(scene, "difference");
			await holds.get(scene)!.release();
			await expect(rowsOf(scene).getByText("Differs").first()).toBeVisible();
		},
		async COLLAPSE_CHECK(scene) {
			await rowsOf(scene).locator(".dt-tree-node__toggle").first().click();
			await expect(rowsOf(scene).getByText("Company currency")).toBeHidden();
		},
		async PICK_CHECK(scene) {
			await scene.page.locator('select[data-fieldname="check"]').selectOption("R2");
			await expect(rowsOf(scene).getByText(`Today: ${R2}`)).toBeVisible();
			await expect(rowsOf(scene).getByText(R1)).toBeHidden();
		},
		async PICK_EARLY_DATE(scene) {
			await scene.page.evaluate(() =>
				(window as unknown as { frappe: { query_report: { set_filter_value(k: string, v: string): void } } }).frappe.query_report.set_filter_value(
					"as_of_date",
					"2026-11-01",
				),
			);
			await expect(scene.page.getByText("The books were not checked on or before")).toBeVisible();
		},
		async CLEAR_CONNECTION(scene) {
			const input = scene.page.locator('input[data-fieldname="connection"]');
			await input.fill("");
			await input.blur();
			await expect(rowsOf(scene).getByText(R1)).toBeHidden();
			await expect(scene.page.locator(".report-summary").getByText("Checks that match")).toBeHidden();
		},
	},
});
