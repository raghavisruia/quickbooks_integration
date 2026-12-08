import type { Route } from "@playwright/test";
import type { Scene } from "../scene";

export const MONITOR = "**/api/method/quickbooks_integration.*get_monitor*";

type Body = { message: Monitor };
type Row = Record<string, unknown>;
interface Monitor {
	connection: string | null;
	rows: Row[];
	total: number;
	summary: { tabs: Record<string, number>; counts: Record<string, number>; alerts: Row[]; paused: number };
	[key: string]: unknown;
}

/** The real rows on page one of All that the shaped "failed rows" view turns into failures. */
const FAILED_AT = [0, 4, 5];
const FAILED_REASONS = [
	"QuickBooks refused the bill: the supplier Coastal Stone Supply is inactive in QuickBooks.",
	"QuickBooks refused the supplier: another supplier has the same display name.",
	"The QuickBooks call timed out. Try again.",
];

function tabOf(route: Route): string {
	const params = new URLSearchParams(route.request().postData() ?? "");
	return params.get("tab") || new URL(route.request().url()).searchParams.get("tab") || "all";
}

/** Fulfils every later get_monitor read with the real body after `change`. */
export async function shape(scene: Scene, change: (body: Monitor, route: Route) => Promise<void> | void): Promise<void> {
	await scene.page.route(MONITOR, async (route) => {
		const response = await route.fetch();
		const body = (await response.json()) as Body;
		await change(body.message, route);
		await route.fulfill({ response, json: body });
	});
}

function asFailed(row: Row, i: number): Row {
	const reason = FAILED_REASONS[i % FAILED_REASONS.length];
	return { ...row, status: "Failed", label: "Failed", theme: "red", reason, text: reason, can_retry: true, retry_count: 1 };
}

/** Three of the real rows fail: the All tab shows them, the Failed tab lists only them. */
export async function shapeFailedRows(scene: Scene): Promise<void> {
	await shape(scene, async (body, route) => {
		const tab = tabOf(route);
		let rows = body.rows;
		if (tab !== "all") {
			// The Failed tab of the site is empty: take the rows from page one of All.
			const params = new URLSearchParams(route.request().postData() ?? "");
			params.set("tab", "all");
			params.set("start", "0");
			const all = (await (await route.fetch({ postData: params.toString() })).json()) as Body;
			rows = all.message.rows;
		}
		const failed = FAILED_AT.map((at, i) => asFailed(rows[at], i));
		const tabs = body.summary.tabs;
		tabs.failed = failed.length;
		tabs.synced -= failed.length;
		body.summary.counts.Failed = failed.length;
		body.summary.counts.Synced -= failed.length;
		if (tab === "all") body.rows = rows.map((row, i) => (FAILED_AT.includes(i) ? failed[FAILED_AT.indexOf(i)] : row));
		else if (tab === "failed") {
			body.rows = failed;
			body.total = failed.length;
		}
	});
}

/** Sync of the connection is paused: the server adds the "Sync is paused." alert. */
export async function shapePaused(scene: Scene): Promise<void> {
	await shape(scene, (body) => {
		body.summary.paused = 1;
		body.summary.alerts = [{ key: "paused", theme: "yellow", title: "Sync is paused." }];
	});
}

/** The company has no QuickBooks connection: the server answers with no connection and no rows. */
export async function shapeNoConnection(scene: Scene): Promise<void> {
	await scene.page.route(MONITOR, (route) =>
		route.fulfill({ status: 200, contentType: "application/json", json: { message: { connection: null, rows: [], total: 0 } } }),
	);
}
