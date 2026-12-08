import type { Browser, BrowserContext, Page, Route } from "@playwright/test";

const VIEWPORT = { width: 1440, height: 900 };
/** Enough for desk transitions and the page skeletons to finish. */
const SETTLE_MS = 600;

/**
 * The capture is read-only: the demo site holds a real sandbox connection.
 * App methods may only read (get_*, open_* and export_rows); core methods
 * that write are refused before they reach the server.
 */
const APP_READS = /^quickbooks_integration\..*\.(get_[a-z_]+|open_[a-z_]+|export_rows)$/;
const CORE_WRITES =
	/(savedocs|frappe\.client\.(save|insert|insert_many|set_value|delete|submit|cancel|rename_doc|bulk_update)|cancel|delete_items|run_doc_method|bulk_update|form\.utils\.add_comment)/;

/** Desk calls that store per-user state (list filters, sidebar): answered locally so a run leaves no trace. */
const USER_STATE = /^frappe\.model\.utils\.user_settings\.save$/;

export function isWrite(method: string): boolean {
	if (method.startsWith("quickbooks_integration.")) return !APP_READS.test(method);
	return CORE_WRITES.test(method);
}

/** A request hold: matching traffic waits until `release`, or fails from `abort` on. */
export interface Hold {
	release(): Promise<void>;
	abort(status?: number): Promise<void>;
}

/** One signed-in desk page per capture path, at 1440 x 900, light theme. */
export interface Scene {
	page: Page;
	context: BrowserContext;
	baseURL: string;
	/** Methods the guard refused in this path, for the flow to assert on. */
	refused: string[];
	goto(path: string): Promise<void>;
	hold(url: string | RegExp): Promise<Hold>;
	settle(ms?: number): Promise<void>;
	close(): Promise<void>;
}

export async function openScene(browser: Browser, baseURL: string, _label: string): Promise<Scene> {
	const context = await browser.newContext({ baseURL, viewport: VIEWPORT, colorScheme: "light" });
	await signIn(context, baseURL);
	const page = await context.newPage();
	const refused: string[] = [];
	await page.route("**/api/method/**", async (route) => {
		const method = route.request().url().split("/api/method/")[1]?.split("?")[0] ?? "";
		if (USER_STATE.test(method)) {
			await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ message: null }) });
		} else if (isWrite(method)) {
			refused.push(method);
			await route.fulfill({
				status: 403,
				contentType: "application/json",
				body: JSON.stringify({ exc_type: "PermissionError", message: "Refused by the read-only capture" }),
			});
		} else await route.fallback();
	});

	return {
		page,
		context,
		baseURL,
		refused,
		async goto(path) {
			// A desk boot sometimes answers "There was an error building this page" under load: try again.
			for (let attempt = 1; ; attempt++) {
				const response = await page.goto(path, { waitUntil: "domcontentloaded" });
				if ((response?.status() ?? 200) < 500 || attempt === 3) return;
				await page.waitForTimeout(1000 * attempt);
			}
		},
		async hold(url) {
			// The handler stays routed for the scene's life: unrouting lets a held request through.
			const held: Route[] = [];
			let status: number | null = null;
			let passing = false;
			const fail = (route: Route) =>
				route.fulfill({
					status: status ?? 500,
					contentType: "application/json",
					// No _server_messages: the desk would open a message dialog over the failed screen.
					body: JSON.stringify({ exc_type: "ServerError", message: "Something went wrong" }),
				});
			await page.route(url, async (route) => {
				if (passing) await route.fallback();
				else if (status === null) held.push(route);
				else await fail(route);
			});
			return {
				async release() {
					passing = true;
					await Promise.all(held.splice(0).map((route) => route.fallback().catch(() => undefined)));
				},
				async abort(next = 500) {
					status = next;
					await Promise.all(held.splice(0).map((route) => fail(route).catch(() => undefined)));
				},
			};
		},
		async settle(ms = SETTLE_MS) {
			await page.waitForTimeout(ms);
			await mask(page);
		},
		async close() {
			await context.close();
		},
	};
}

/**
 * Signs in with DESK_SID (a session id from `bench browse --user Administrator`)
 * or DESK_PWD. Both come from the command line only; neither is written anywhere.
 */
async function signIn(context: BrowserContext, baseURL: string): Promise<void> {
	const sid = process.env.DESK_SID;
	if (sid) {
		await context.addCookies([{ name: "sid", value: sid, url: baseURL }]);
		return;
	}
	const password = process.env.DESK_PWD;
	if (!password) throw new Error("Set DESK_SID or DESK_PWD on the command line");
	const login = await context.request.post("/api/method/login", {
		form: { usr: process.env.DESK_USER ?? "Administrator", pwd: password },
	});
	if (!login.ok()) throw new Error(`login failed: ${login.status()}`);
}

/** Hides the sandbox Client ID and the signed-in person's name before a screenshot. */
async function mask(page: Page): Promise<void> {
	await page.evaluate(() => {
		for (const input of document.querySelectorAll<HTMLInputElement>('input[data-fieldname="client_id"]')) {
			if (input.value.length > 8) input.value = `${input.value.slice(0, 4)}••••••••••••${input.value.slice(-4)}`;
		}
		const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
		for (let node = walker.nextNode(); node; node = walker.nextNode()) {
			const text = node.nodeValue ?? "";
			// A long run of letters and digits is a key or an ID (the Client ID in the activity log).
			if (/[A-Za-z0-9]{40,}/.test(text)) node.nodeValue = text.replace(/([A-Za-z0-9]{4})[A-Za-z0-9]{32,}([A-Za-z0-9]{4})/g, "$1••••••••••••$2");
			if (/raghav/i.test(node.nodeValue ?? "")) node.nodeValue = (node.nodeValue ?? "").replace(/raghav@[a-z.]+/gi, "john.doe@nova.com").replace(/Raghav( Ruia)?/g, "John Doe");
		}
	});
}
