import { expect, type Locator } from "@playwright/test";
import { setup } from "xstate";
import { defineFlow } from "../flow";
import type { Hold, Scene } from "../scene";

type Event =
	| { type: "LOADS" }
	| { type: "FAILS" }
	| { type: "FILTER_ENTITY" }
	| { type: "FILTER_ERRORS" }
	| { type: "OPEN_LOG" }
	| { type: "SCROLL_TO_BODY" }
	| { type: "OPEN_FAILED_LOG" }
	| { type: "SCROLL_TO_ERROR" };

const LIST = /frappe\.desk\.reportview\.get(\?|$)/;
const GETDOC = /frappe\.desk\.form\.load\.getdoc/;
const USER_SETTINGS = /frappe\.model\.utils\.user_settings\.save/;
/** A real Invoice create on the site; the failed-call state reshapes it as a refused create. */
const FAILED_LOG = "u7t0vsl756";

const holds = new WeakMap<Scene, Hold>();

/** The answer QuickBooks gives a create that names an inactive customer, as the client logs it. */
const FAULT = {
	Fault: {
		Error: [
			{
				Message: "Object Not Found",
				Detail:
					"Object Not Found : Something you're trying to use has been made inactive. Check the fields with accounts, customers, items, vendors or employees.",
				code: "610",
				element: "",
			},
		],
		type: "ValidationFault",
	},
	time: "2026-11-23T04:12:09.512-08:00",
};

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

const rows = (scene: Scene) => scene.page.locator(".frappe-list .list-row-container:has(input.list-row-checkbox)");
const field = (scene: Scene, name: string) => scene.page.locator(`.frappe-control[data-fieldname="${name}"]`);

/** The form's last section: the request, the response and the error, each in its own box. */
const bodySection = (scene: Scene) =>
	scene.page.locator(".form-section", { has: scene.page.locator(".section-head", { hasText: "Request and Response" }) });

/**
 * The QuickBooks API Log list and its read-only form. The list is the desk's ListView with one
 * formatter (the endpoint path); the form disables Save and indents the stored JSON on refresh.
 */
const machine = setup({ types: { events: {} as Event } }).createMachine({
	id: "api-log",
	initial: "loading",
	states: {
		loading: {
			meta: { description: "The list read is in flight: the filter bar and a bare header row with only the select-all box, no skeleton rows." },
			on: { LOADS: "list", FAILS: "failed" },
		},
		list: {
			meta: {
				description:
					"Every call, newest first: entity, connection, method, endpoint path, HTTP status, a Success badge; 20 of the whole count.",
			},
			on: { FILTER_ENTITY: "filtered", FILTER_ERRORS: "noErrors", OPEN_FAILED_LOG: "failedLog" },
		},
		failed: {
			meta: { description: "Shaped: the list read answers 500. The desk shows no error and no retry: the same bare header as while loading." },
		},
		filtered: {
			meta: { description: "The Entity filter is Invoice: only the five invoice calls." },
			on: { OPEN_LOG: "record" },
		},
		noErrors: {
			meta: {
				description:
					"The Status filter is Error and no call has failed on this site: the desk's empty list with no word that this is good news.",
			},
		},
		record: {
			meta: {
				description:
					"One invoice create: connection, method, the endpoint broken after each /, HTTP 200, Success, the Intuit IDs and the Sales Invoice it came from; no Save.",
			},
			on: { SCROLL_TO_BODY: "recordBody" },
		},
		recordBody: {
			meta: {
				description:
					"Request and Response: the stored one-line JSON indented, the Authorization header shown as [REDACTED].",
			},
		},
		failedLog: {
			meta: {
				description:
					"Shaped: the same create refused by QuickBooks: HTTP 400 and an Error status in the fields and the title badge.",
			},
			on: { SCROLL_TO_ERROR: "failedLogBody" },
		},
		failedLogBody: {
			meta: {
				description:
					"Shaped: the Fault from QuickBooks in Response, indented, and the Error field with the client's one line.",
			},
		},
	},
});

export default defineFlow<Event>({
	id: "api-log",
	title: "API log",
	source:
		"doctype/quickbooks_api_log/quickbooks_api_log_list.js (endpoint formatter), quickbooks_api_log.js (disable_save, show_indented, show_endpoint), api/log.py (log_call: Success or Error); the desk's ListView and Form",
	machine,
	async enter(scene) {
		// The desk saves the last list filters per user; the capture must not change them.
		await scene.page.route(USER_SETTINGS, (route) => route.fulfill({ json: { message: null } }));
		await scene.page.route(GETDOC, async (route) => {
			if (!route.request().url().includes(`name=${FAILED_LOG}`)) return route.fallback();
			const response = await route.fetch();
			const body = await response.json();
			const doc = body.docs[0];
			Object.assign(doc, {
				http_status: 400,
				status: "Error",
				duration_ms: 412,
				response: JSON.stringify(FAULT),
				error: "HTTP 400 from QuickBooks.",
			});
			await route.fulfill({ response, json: body });
		});
		holds.set(scene, await scene.hold(LIST));
		await openDesk(scene, "/desk/quickbooks-api-log", scene.page.locator(".standard-filter-section"));
		await expect(rows(scene)).toHaveCount(0);
	},
	frame(scene, state) {
		return state === "recordBody" || state === "failedLogBody" ? bodySection(scene) : null;
	},
	events: {
		async LOADS(scene) {
			await holds.get(scene)!.release();
			await expect(rows(scene).first()).toBeVisible();
			await expect(scene.page.getByText(/^20 of \d+$/)).toBeVisible();
		},
		async FAILS(scene) {
			const failed = scene.page.waitForResponse((response) => LIST.test(response.url()) && response.status() === 500);
			await holds.get(scene)!.abort();
			await failed;
			await scene.page.waitForTimeout(2000);
			await expect(rows(scene)).toHaveCount(0);
		},
		async FILTER_ENTITY(scene) {
			await scene.page.locator('.standard-filter-section input[data-fieldname="entity"]').fill("Invoice");
			await expect(rows(scene)).toHaveCount(5);
		},
		async FILTER_ERRORS(scene) {
			await scene.page.locator('.standard-filter-section select[data-fieldname="status"]').selectOption("Error");
			await expect(scene.page.locator(".frappe-list .no-result")).toBeVisible();
		},
		async OPEN_LOG(scene) {
			await rows(scene).locator(".list-row .list-subject a").first().click();
			await expect(field(scene, "http_status").getByText("200")).toBeVisible();
			await expect(field(scene, "entity").getByText("Invoice")).toBeVisible();
		},
		async SCROLL_TO_BODY(scene) {
			await bodySection(scene).scrollIntoViewIfNeeded();
			await expect(field(scene, "request").locator("pre")).toContainText('"method": "');
		},
		async OPEN_FAILED_LOG(scene) {
			await scene.goto(`/desk/quickbooks-api-log/${FAILED_LOG}`);
			await expect(field(scene, "http_status").getByText("400")).toBeVisible();
		},
		async SCROLL_TO_ERROR(scene) {
			await bodySection(scene).scrollIntoViewIfNeeded();
			await expect(field(scene, "error").locator("pre")).toContainText("HTTP 400 from QuickBooks.");
			await expect(field(scene, "response").locator("pre")).toContainText('"Message": "Object Not Found"');
		},
	},
});
