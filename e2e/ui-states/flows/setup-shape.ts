import { expect } from "@playwright/test";
import type { Scene } from "../scene";

/** The page's read of its whole state, and the reads of the Move data and Go live steps. */
export const SETUP = "**/api/method/quickbooks_integration.*quickbooks_setup.get_setup_state*";
export const OPEN_MIGRATE = "**/api/method/quickbooks_integration.*quickbooks_setup.open_migrate*";
export const MIGRATE_STATE = "**/api/method/quickbooks_integration.*quickbooks_setup.get_migrate_state*";
export const GO_LIVE = "**/api/method/quickbooks_integration.*quickbooks_setup.get_go_live_state*";
export const OPEN_TAXES = "**/api/method/quickbooks_integration.*quickbooks_setup.open_taxes*";
export const SAVE_CONNECT = "**/api/method/quickbooks_integration.*quickbooks_setup.save_connect*";

export type Json = Record<string, any>;

/** Fulfils every later match of `url` with the real body after `change`. */
export async function shape(scene: Scene, url: string, change: (message: Json) => Json | void): Promise<void> {
	await scene.page.route(url, async (route) => {
		const response = await route.fetch();
		const body = await response.json();
		const changed = change(body.message);
		if (changed) body.message = changed;
		await route.fulfill({ response, json: body });
	});
}

/** The Move data step reads its view with open_migrate first and get_migrate_state on each poll. */
export async function shapeMigrate(scene: Scene, change: (view: Json) => void): Promise<void> {
	await shape(scene, OPEN_MIGRATE, change);
	await shape(scene, MIGRATE_STATE, change);
}

/** The connection of the setup state; the shaped states change only its fields. */
export async function shapeConnection(scene: Scene, change: (doc: Json, state: Json) => void): Promise<void> {
	await shape(scene, SETUP, (state) => {
		if (state.connection) change(state.connection, state);
	});
}

export function stepUrl(step: string): string {
	return `/desk/quickbooks-setup?connection=QBC-0001&step=${step}`;
}

/** Opens one step from the URL and waits for its title. */
export async function openStep(scene: Scene, step: string, title: string): Promise<void> {
	await scene.goto(stepUrl(step));
	await expect(scene.page.locator(".qbs-title")).toHaveText(title);
}

export const TITLES = {
	start: "Move your books from QuickBooks to ERPNext",
	connect: "Connect your QuickBooks account",
	company: "Set up your company",
	taxes: "Map your taxes",
	migrate: "Move your data to ERPNext",
	go_live: "Choose how you work after the move",
} as const;

/** A first visit: no QuickBooks company exists yet. */
export function noConnection(state: Json): Json {
	return { ...state, connection: null, connections: [], companies: [], any_complete: false, setup_complete: false, step_status: {}, current_step: "start" };
}

/** A second company, half-way through its setup, for the summary list. */
export const SECOND_COMPANY = {
	name: "QBC-0002",
	setup_complete: false,
	status: "Connected",
	environment: "Production",
	qbo_company: "Nova Labs LLC",
	company: null,
	next_step: "Map taxes",
};

export const NAME_ACTION = {
	key: "name_collision",
	severity: "action",
	title: "Name collision: Cool Cars",
	detail: "Cool Cars exists as a QuickBooks customer and a QuickBooks supplier. Rename one of them in QuickBooks or in ERPNext.",
	count: 1,
	names: ["Cool Cars"],
};

export const PAIRS = [
	{ entity: "Customer", qbo_id: "1", qbo_name: "Amy's Bird Sanctuary", name: "Amy's Bird Sanctuary" },
	{ entity: "Customer", qbo_id: "3", qbo_name: "Cool Cars", name: "Cool Cars" },
	{ entity: "Supplier", qbo_id: "41", qbo_name: "Hall Properties", name: "Hall Properties" },
	{ entity: "Item", qbo_id: "5", qbo_name: "Rock Fountain", name: "Rock Fountain" },
];
