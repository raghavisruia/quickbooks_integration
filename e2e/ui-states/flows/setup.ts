import { expect, type Route } from "@playwright/test";
import { setup as machineSetup } from "xstate";
import { defineFlow } from "../flow";
import type { Hold, Scene } from "../scene";
import {
	GO_LIVE,
	NAME_ACTION,
	OPEN_MIGRATE,
	OPEN_TAXES,
	PAIRS,
	SAVE_CONNECT,
	SECOND_COMPANY,
	SETUP,
	TITLES,
	noConnection,
	openStep,
	shape,
	shapeConnection,
	shapeMigrate,
	stepUrl,
	type Json,
} from "./setup-shape";

type Event = { type: string };

const holds = new WeakMap<Scene, Record<string, Hold>>();
const saves = new WeakMap<Scene, Route[]>();

/** How the desk answers a save that lost a race: a 417 with the message in _server_messages. */
const SAVE_REFUSED = {
	exc_type: "TimestampMismatchError",
	_server_messages: JSON.stringify([
		JSON.stringify({
			message: "Error: Document has been modified after you have opened it. Please refresh to get the latest document.",
			title: "Message",
			indicator: "red",
		}),
	]),
};

async function hold(scene: Scene, key: string, url: string): Promise<void> {
	const all = holds.get(scene) ?? {};
	all[key] = await scene.hold(url);
	holds.set(scene, all);
}

function held(scene: Scene, key: string): Hold {
	const found = holds.get(scene)?.[key];
	if (!found) throw new Error(`no hold ${key}`);
	return found;
}

const body = (scene: Scene) => scene.page.locator(".qbs-body");
const next = (scene: Scene) => scene.page.locator(".qbs-next");
const toast = (scene: Scene, text: string) => expect(scene.page.getByText(text, { exact: true }).last()).toBeVisible();

const d = (description: string, transient = false) => ({ meta: { description, transient } });

/**
 * The guided setup page. In the code: `load()` picks the summary or a step from `arriving`,
 * `has_overview()`, the URL step and `is_locked()`; each step renderer then picks its own body
 * from fields of the state (status, home_currency, last_error, tax_failure, job_running,
 * readiness_running, started, failure, result) read in order.
 */
const machine = machineSetup({ types: { events: {} as Event } }).createMachine({
	id: "setup",
	initial: "skeleton",
	states: {
		skeleton: {
			...d("The first read of the setup state is in flight: the page shows the summary skeleton."),
			on: { LOADS: "summary", FAILS: "failed", FIRST_VISIT: "firstVisit" },
		},
		failed: {
			...d("The read failed: the setup could not load, with Try again."),
			on: { RETRY: "summary" },
		},
		summary: {
			...d("A finished setup opens on the summary: one row for Nova Inc with its badge, the review count and Edit."),
			on: {
				STEP_URL_SLOW: "stepSkeleton",
				OPEN_START: "start",
				OPEN_CONNECT: "connect",
				OPEN_COMPANY: "company",
				OPEN_TAXES: "taxes",
				OPEN_MIGRATE: "migrate",
				OPEN_MIGRATE_SLOW: "migrateLoading",
				OPEN_GO_LIVE: "goLive",
				OPEN_GO_LIVE_SLOW: "goLiveLoading",
				ACCESS_REFUSED: "summaryReconnect",
				SECOND_COMPANY: "summaryTwoCompanies",
				LAST_COMPANY_GONE: "summaryEmpty",
			},
		},
		summaryReconnect: d("Shaped: QuickBooks refused the stored sign-in. The headline makes no claim and the row shows Reconnect needed in red."),
		summaryTwoCompanies: d("Shaped: a second QuickBooks company is half-way through setup. Its row says In setup, names the next step and offers Continue setup."),
		summaryEmpty: d(
			"The summary with no company: 'No QuickBooks company yet' and Start setup. Not reachable: with no connection, load() always opens the Before you start step instead.",
			true,
		),
		stepSkeleton: d("A reload on a step (?connection=…&step=connect) while the state loads: bar, captions, title and body as skeletons."),
		firstVisit: {
			...d("Shaped, first visit: no QuickBooks company exists. The page opens on Before you start; only the first two captions open."),
			on: { CONTINUE: "connectNew", HOVER_LOCKED_STEP: "lockedStep" },
		},
		lockedStep: d("Shaped, first visit: a locked caption says 'Complete the earlier steps first.' in a tooltip."),
		connectNew: {
			...d("Shaped, first visit: the Connect step for a new company. The environment is a choice, and the keys are empty."),
			on: { CONTINUE_GATED: "connectNewGated", CONNECT_WITHOUT_KEYS: "connectNoKeys" },
		},
		connectNewGated: d("Shaped, first visit: Save & continue before connecting. The button looks inactive and the toast says 'Connect to QuickBooks first.'"),
		connectNoKeys: d("Shaped, first visit: Connect to QuickBooks with no Client ID. The toast asks for it, and nothing is sent."),
		start: d("Step 1, Before you start: the four things to do in the Intuit developer portal, with the redirect URI to copy."),
		connect: {
			...d("Step 2, Connect: the environment is fixed, the keys show as saved, and Connected names Nova Inc, the country and USD."),
			on: {
				PROFILE_PENDING: "connectReading",
				PROFILE_FAILED: "connectFailed",
				ACCESS_REFUSED: "connectReconnect",
				SAVE: "connectSaving",
				PHONE: "connectPhone",
			},
		},
		connectReading: d("Shaped: connected, and the company profile is still being read. A skeleton line says 'Reading your QuickBooks company…'; Save & continue is held."),
		connectFailed: d("Shaped: the profile read failed. A red alert gives the reason with Try again; Save & continue is held."),
		connectReconnect: d("Shaped: QuickBooks refused the stored sign-in. A yellow alert asks to connect again."),
		connectSaving: {
			...d("Save & continue is in flight (the save is held): the button is marked busy and the step stays as it is."),
			on: { SAVE_FAILS: "connectSaveFailed", SAVES: "nextStepLoading" },
		},
		connectSaveFailed: d("Shaped: the save failed (a 417 as the desk sends it). The server message shows in a dialog, and the step keeps what was typed."),
		nextStepLoading: d(
			"After a save, the bar and the footer stay and only the body shows the skeleton while the next step loads. Not reachable: the capture refuses every save.",
			true,
		),
		connectPhone: d("Connect at phone width: the six captions give way to one line, 'Step 2 of 6 · Connect'."),
		company: {
			...d("Step 3, Company: the migration has started, so the company and the dates show as fixed values."),
			on: { MIGRATION_NOT_STARTED: "companyEditable" },
		},
		companyEditable: {
			...d("Shaped: before the migration starts. Create new or Use existing, the company name, the start date and older transactions."),
			on: { USE_EXISTING: "companyExisting" },
		},
		companyExisting: d("Shaped: Use existing picked. A company picker that lists only USD companies with no QuickBooks company."),
		taxes: {
			...d("Step 4, Map taxes: the two QuickBooks tax codes with their templates, all Mapped, and the opening balance account."),
			on: {
				OPEN_MORE: "taxesMoreOptions",
				TAX_JOB_RUNS: "taxesLoading",
				TAX_LOAD_FAILED: "taxesFailed",
				TAX_CODES_NOT_LOADED: "taxesNotLoaded",
				NO_TAX_CODES: "taxesEmpty",
				CODE_UNMAPPED: "taxesToMap",
			},
		},
		taxesMoreOptions: d("More options is open: the warehouse, the groups, the class and location targets and the stock value tolerance."),
		taxesLoading: d("Shaped: the tax code job runs. Skeleton rows and 'ERPNext reads your tax codes from QuickBooks…'; Save & continue is held."),
		taxesFailed: d("Shaped: the tax code job failed. A red alert with the reason and Try again."),
		taxesNotLoaded: d("Shaped: the tax codes were never loaded and the step's own load queued nothing. An empty state offers Load tax codes."),
		taxesEmpty: d("Shaped: QuickBooks has no tax codes for this company. An empty state says there is nothing to map."),
		taxesToMap: {
			...d("Shaped: one code has no template yet. Its badge says To map, and Save & continue looks inactive."),
			on: { CONTINUE_GATED: "taxesGated" },
		},
		taxesGated: d("Shaped: Save & continue with a code still To map. The toast names the code."),
		migrate: {
			...d("Step 5, Move data, finished: the four parts are done with their counts, Books match, and 6 records need review."),
			on: { NOT_STARTED: "migrateBefore", RUNNING: "migrateRunning", STOPPED: "migrateStopped", BOOKS_DIFFER: "migrateBooksDiffer" },
		},
		migrateLoading: {
			...d("The step's own read is in flight: two skeleton cards; Start migration is held."),
			on: { FAILS: "migrateFailed" },
		},
		migrateFailed: {
			...d("The step's read failed: 'The step could not load' with Try again."),
			on: { RETRY: "migrate" },
		},
		migrateBefore: {
			...d("Shaped: before the start. The check of the data found nothing to act on, with 6 notes; Start migration."),
			on: {
				HOVER_NOTES: "migrateNotes",
				CHECK_RUNS: "migrateChecking",
				NOT_CHECKED: "migrateNotChecked",
				CHECK_FAILED: "migrateCheckFailed",
				NAME_COLLISION: "migrateAction",
				NEEDS_MATCH: "migrateFindMatches",
				PAIRS_FOUND: "migratePairs",
			},
		},
		migrateNotes: d("Shaped, before the start: the notes hover card lists each note of the check."),
		migrateChecking: d("Shaped: the check of the data runs. Skeleton rows and 'ERPNext reads your QuickBooks lists…'."),
		migrateNotChecked: d("Shaped: no check has run. An empty state offers Check my data."),
		migrateCheckFailed: d("Shaped: the check of the data did not end. A red alert with Try again."),
		migrateAction: {
			...d("Shaped: the check found a name collision to fix by hand, with See names."),
			on: { SEE_NAMES: "migrateNames" },
		},
		migrateNames: d("Shaped: See names opens a dialog with the names behind the row."),
		migrateFindMatches: d("Shaped, existing company: the records that are already in ERPNext are not searched yet. Find matching records."),
		migratePairs: {
			...d("Shaped, existing company: four QuickBooks records match ERPNext records, not reviewed yet."),
			on: { REVIEW_PAIRS: "migratePairsDialog" },
		},
		migratePairsDialog: d("Shaped: Review pairs opens the dialog, but the table under the header stays empty: drawing it throws 'Cannot read properties of null (reading insertRule)'."),
		migrateRunning: d("Shaped: the migration runs. Customers are done, opening balances are moving, the rest waits; the user may leave."),
		migrateStopped: d("Shaped: the migration stopped. A red alert gives the reason, the stopped part is marked, and the footer says Resume."),
		migrateBooksDiffer: d("Shaped: the migration ended and the books do not match. The red badge and the checks that differ."),
		goLive: {
			...d("Step 6, Go live: Keep QuickBooks in sync is on, both ways, and two recurring documents wait to be turned on."),
			on: { OPEN_RULES: "goLiveRules", NOT_RECONCILED: "goLiveLocked", PICK_RECURRING: "goLiveConfirm" },
		},
		goLiveLoading: {
			...d("The step's own read is in flight: two skeleton cards; Activate is held."),
			on: { FAILS: "goLiveFailed" },
		},
		goLiveFailed: d("The step's read failed: 'The step could not load' with Try again."),
		goLiveRules: d("Sync rules is open: the conflict and edit rules, the poll interval, the attachment limit and Copy attachments."),
		goLiveLocked: d("Shaped: the books are not reconciled. Keep QuickBooks in sync is off and cannot be turned on."),
		goLiveConfirm: d("A recurring document picked and Activate pressed: the desk asks to stop the template in QuickBooks first (not confirmed here)."),
	},
});

async function summaryLoaded(scene: Scene): Promise<void> {
	await expect(scene.page.locator(".qbs-co-row").first()).toBeVisible();
}

async function migrateView(scene: Scene, change: (view: Json) => void, marker: string): Promise<void> {
	await shapeMigrate(scene, change);
	await openStep(scene, "migrate", TITLES.migrate);
	await expect(body(scene).getByText(marker).first()).toBeVisible();
}

function before(view: Json): void {
	view.started = false;
	view.job_running = false;
	view.failure = null;
	view.result = null;
}

async function taxesWith(scene: Scene, change: (state: Json) => void, marker: string): Promise<void> {
	await shape(scene, SETUP, (state) => {
		if (state.connection) change(state);
	});
	await openStep(scene, "taxes", TITLES.taxes);
	await expect(body(scene).getByText(marker).first()).toBeVisible();
}

/** The Client Secret placeholder ends with the stored secret's last four characters; the screenshots show made-up ones. */
async function maskSecretHint(scene: Scene): Promise<void> {
	await scene.page.evaluate(() => {
		for (const input of document.querySelectorAll<HTMLInputElement>('input[data-fieldname="client_secret"]')) {
			if (input.placeholder) input.placeholder = "••••••••k3Qa";
		}
	});
}

export default defineFlow<Event>({
	id: "setup",
	title: "Guided setup",
	source:
		"page/quickbooks_setup/quickbooks_setup.js: load(), render(), render_loading(), render_error(); public/js/quickbooks_setup/steps_*.js: render_connected(), connect_gate(), render_taxes(), paint_migrate(), paint_go_live()",
	machine,
	settle: Object.fromEntries(Object.keys(machine.states).map((state) => [state, maskSecretHint])),
	async enter(scene) {
		await hold(scene, "state", SETUP);
		await scene.goto("/desk/quickbooks-setup");
		// The first desk load of a run can be slow while other captures run beside it.
		await expect(scene.page.locator(".qbs-skeleton-summary")).toBeVisible({ timeout: 45_000 });
	},
	events: {
		async LOADS(scene) {
			await held(scene, "state").release();
			await summaryLoaded(scene);
		},
		async FAILS(scene) {
			const state = holds.get(scene)?.migrate ?? holds.get(scene)?.goLive ?? held(scene, "state");
			await state.abort();
			const title = state === holds.get(scene)?.state ? "The setup could not load" : "The step could not load";
			await expect(scene.page.getByText(title)).toBeVisible();
		},
		async RETRY(scene) {
			const migrate = holds.get(scene)?.migrate;
			if (migrate) {
				await migrate.release();
				await body(scene).getByRole("button", { name: "Try again" }).click();
				await expect(body(scene).getByText("Books match", { exact: true })).toBeVisible();
				return;
			}
			await held(scene, "state").release();
			await scene.page.getByRole("button", { name: "Try again" }).click();
			await summaryLoaded(scene);
		},
		async FIRST_VISIT(scene) {
			await shape(scene, SETUP, noConnection);
			await scene.goto("/desk/quickbooks-setup");
			await expect(scene.page.locator(".qbs-title")).toHaveText(TITLES.start);
		},
		async HOVER_LOCKED_STEP(scene) {
			await scene.page.locator(".qbs-steps li").nth(3).hover();
			await expect(scene.page.getByText("Complete the earlier steps first.")).toBeVisible();
		},
		async CONTINUE(scene) {
			await next(scene).click();
			await expect(scene.page.locator(".qbs-title")).toHaveText(TITLES.connect);
		},
		async CONTINUE_GATED(scene) {
			const message = (await scene.page.locator(".qbs-title").textContent()) === TITLES.connect ? "Connect to QuickBooks first." : "Select a template for California 8%, or select Do not map.";
			await next(scene).click();
			await toast(scene, message);
		},
		async CONNECT_WITHOUT_KEYS(scene) {
			await body(scene).getByRole("button", { name: "Connect to QuickBooks" }).click();
			await toast(scene, "Enter the Client ID first.");
		},
		async STEP_URL_SLOW(scene) {
			await hold(scene, "step", SETUP);
			await scene.goto(stepUrl("connect"));
			await expect(scene.page.locator(".qbs-title .es-skeleton, .qbs-title [class*='skeleton']").first()).toBeVisible();
		},
		OPEN_START: (scene) => openStep(scene, "start", TITLES.start),
		async OPEN_CONNECT(scene) {
			await openStep(scene, "connect", TITLES.connect);
			await expect(body(scene).getByText("Nova Inc · United States · USD")).toBeVisible();
		},
		async OPEN_COMPANY(scene) {
			await openStep(scene, "company", TITLES.company);
			await expect(body(scene).getByText("The company and the dates stay the same after the migration starts.")).toBeVisible();
		},
		async OPEN_TAXES(scene) {
			await openStep(scene, "taxes", TITLES.taxes);
			await expect(body(scene).getByText("California 8%")).toBeVisible();
		},
		async OPEN_MIGRATE(scene) {
			await openStep(scene, "migrate", TITLES.migrate);
			await expect(body(scene).getByText("Books match", { exact: true })).toBeVisible();
		},
		async OPEN_MIGRATE_SLOW(scene) {
			await hold(scene, "migrate", OPEN_MIGRATE);
			await openStep(scene, "migrate", TITLES.migrate);
			await expect(body(scene).locator(".qbs-migrate > *").first()).toBeVisible();
		},
		async OPEN_GO_LIVE(scene) {
			await openStep(scene, "go_live", TITLES.go_live);
			await expect(body(scene).getByText("Recurring documents")).toBeVisible();
		},
		async OPEN_GO_LIVE_SLOW(scene) {
			await hold(scene, "goLive", GO_LIVE);
			await openStep(scene, "go_live", TITLES.go_live);
			await expect(body(scene).locator(".qbs-go-live > *").first()).toBeVisible();
		},
		async ACCESS_REFUSED(scene) {
			const onStep = (await scene.page.locator(".qbs-title").isVisible()) && (await scene.page.locator(".qbs-title").textContent()) === TITLES.connect;
			await shape(scene, SETUP, (state) => {
				if (state.connection) state.connection.status = "Reconnect Needed";
				for (const company of state.companies ?? []) company.status = "Reconnect Needed";
			});
			if (onStep) {
				await openStep(scene, "connect", TITLES.connect);
				await expect(body(scene).getByText("Connect again to give ERPNext access to QuickBooks.")).toBeVisible();
			} else {
				await scene.goto("/desk/quickbooks-setup");
				await expect(body(scene).getByText("Reconnect needed")).toBeVisible();
			}
		},
		async SECOND_COMPANY(scene) {
			await shape(scene, SETUP, (state) => {
				state.connections = [...(state.connections ?? []), { name: SECOND_COMPANY.name, status: "Connected", setup_complete: 0 }];
				if (state.companies) state.companies = [...state.companies, SECOND_COMPANY];
			});
			await scene.goto("/desk/quickbooks-setup");
			await expect(body(scene).getByText("Nova Labs LLC")).toBeVisible();
		},
		async LAST_COMPANY_GONE() {},
		async PROFILE_PENDING(scene) {
			await shapeConnection(scene, (doc) => {
				doc.home_currency = null;
				doc.last_error = null;
			});
			await openStep(scene, "connect", TITLES.connect);
			await expect(body(scene).getByText("Reading your QuickBooks company…")).toBeVisible();
		},
		async PROFILE_FAILED(scene) {
			await shapeConnection(scene, (doc) => {
				doc.home_currency = null;
				doc.last_error = "QuickBooks did not answer when ERPNext read the company profile. Try again in a minute.";
			});
			await openStep(scene, "connect", TITLES.connect);
			await expect(body(scene).getByText("QuickBooks did not connect")).toBeVisible();
		},
		async SAVE(scene) {
			// The save never reaches the server: it waits here until SAVE_FAILS answers it.
			const pending: Route[] = [];
			saves.set(scene, pending);
			await scene.page.route(SAVE_CONNECT, (route) => {
				pending.push(route);
			});
			await next(scene).click();
			await expect(next(scene)).toHaveAttribute("aria-busy", "true");
		},
		async SAVE_FAILS(scene) {
			await expect.poll(() => saves.get(scene)?.length ?? 0).toBeGreaterThan(0);
			for (const route of saves.get(scene)!.splice(0)) await route.fulfill({ status: 417, json: SAVE_REFUSED });
			await expect(next(scene)).not.toHaveAttribute("aria-busy", "true");
			await expect(scene.page.locator(".modal.show").getByText("Document has been modified")).toBeVisible();
		},
		async SAVES() {},
		async PHONE(scene) {
			await scene.page.setViewportSize({ width: 390, height: 844 });
			await expect(scene.page.locator(".qbs-step-of")).toHaveText("Step 2 of 6 · Connect");
		},
		async MIGRATION_NOT_STARTED(scene) {
			await shapeConnection(scene, (doc) => {
				doc.migration_started = false;
			});
			await openStep(scene, "company", TITLES.company);
			await expect(body(scene).getByText("Create new")).toBeVisible();
		},
		async USE_EXISTING(scene) {
			await body(scene).getByText("Use existing", { exact: true }).click();
			await expect(body(scene).getByText("The list shows the companies that use USD")).toBeVisible();
		},
		async OPEN_MORE(scene) {
			await body(scene).getByRole("button", { name: "More options" }).click();
			await expect(body(scene).getByText("Stock value tolerance")).toBeVisible();
		},
		TAX_JOB_RUNS: (scene) =>
			taxesWith(scene, (state) => {
				state.job_running = true;
			}, "ERPNext reads your tax codes from QuickBooks…"),
		TAX_LOAD_FAILED: (scene) =>
			taxesWith(scene, (state) => {
				state.tax_failure = "QuickBooks refused the request for tax codes: the sign-in has expired. Connect again, then try again.";
			}, "The tax codes did not load"),
		async TAX_CODES_NOT_LOADED(scene) {
			// The step's own load would queue nothing here: it answers that nothing was queued.
			await scene.page.route(OPEN_TAXES, (route) => route.fulfill({ json: { message: { queued: false } } }));
			await taxesWith(scene, (state) => {
				state.connection.tax_codes_loaded_on = null;
				state.tax_maps = [];
			}, "ERPNext reads your tax codes from QuickBooks…");
			await expect(body(scene).getByText("The tax codes are not loaded")).toBeVisible();
		},
		NO_TAX_CODES: (scene) =>
			taxesWith(scene, (state) => {
				state.tax_maps = [];
			}, "No tax codes"),
		CODE_UNMAPPED: (scene) =>
			taxesWith(scene, (state) => {
				state.tax_maps[0].status = "Needs Mapping";
				state.tax_maps[0].sales_template = null;
			}, "To map"),
		NOT_STARTED: (scene) => migrateView(scene, before, "Check your data"),
		async HOVER_NOTES(scene) {
			await body(scene).locator(".qbs-notes").hover();
			await expect(scene.page.locator(".qbs-notes-card")).toBeVisible();
		},
		CHECK_RUNS: (scene) =>
			migrateView(scene, (view) => {
				before(view);
				view.readiness = null;
				view.checked_on = null;
				view.readiness_running = true;
			}, "ERPNext reads your QuickBooks lists…"),
		NOT_CHECKED: (scene) =>
			migrateView(scene, (view) => {
				before(view);
				view.readiness = null;
				view.checked_on = null;
				view.readiness_running = false;
			}, "Your data is not checked yet"),
		CHECK_FAILED: (scene) =>
			migrateView(scene, (view) => {
				before(view);
				view.readiness = { actions: [], notes: [], failed: true };
			}, "The check of your data did not end"),
		NAME_COLLISION: (scene) =>
			migrateView(scene, (view) => {
				before(view);
				view.readiness.actions = [NAME_ACTION];
			}, "Name collision: Cool Cars"),
		async SEE_NAMES(scene) {
			await body(scene).getByRole("button", { name: "See names" }).click();
			await expect(scene.page.locator(".modal.show .qbs-names")).toBeVisible();
		},
		NEEDS_MATCH: (scene) =>
			migrateView(scene, (view) => {
				before(view);
				view.needs_match = true;
				view.pairs = null;
			}, "Find matching records"),
		PAIRS_FOUND: (scene) =>
			migrateView(scene, (view) => {
				before(view);
				view.needs_match = true;
				view.pairs = PAIRS;
				view.match_accepted = false;
			}, "4 QuickBooks records match ERPNext records."),
		async REVIEW_PAIRS(scene) {
			await body(scene).getByRole("button", { name: "Review pairs" }).click();
			await expect(scene.page.locator(".modal.show .dt-header").first()).toBeVisible();
		},
		RUNNING: (scene) =>
			migrateView(scene, (view) => {
				view.job_running = true;
				view.failure = null;
				view.result = null;
				view.checklist = [
					{ key: "masters", label: "Customers, suppliers, and items", status: "done", records: 189 },
					{ key: "opening", label: "Opening balances", status: "running", records: 0 },
					{ key: "history", label: "Older transactions", status: "waiting", records: 0 },
					{ key: "reconcile", label: "Check that the books match", status: "waiting", records: 0 },
				];
			}, "You can leave this page. The migration continues."),
		STOPPED: (scene) =>
			migrateView(scene, (view) => {
				view.job_running = false;
				view.failure = "QuickBooks refused the request for the trial balance: the sign-in has expired. Connect again, then resume.";
				view.result = null;
				view.checklist = [
					{ key: "masters", label: "Customers, suppliers, and items", status: "done", records: 189 },
					{ key: "opening", label: "Opening balances", status: "failed", records: 0 },
					{ key: "history", label: "Older transactions", status: "waiting", records: 0 },
					{ key: "reconcile", label: "Check that the books match", status: "waiting", records: 0 },
				];
			}, "The migration stopped"),
		BOOKS_DIFFER: (scene) =>
			migrateView(scene, (view) => {
				view.result.match = false;
				view.result.checks[1] = { ...view.result.checks[1], ok: false, differences: 2 };
				view.result.checks[3] = { ...view.result.checks[3], ok: false, differences: 1 };
			}, "Books do not match"),
		async OPEN_RULES(scene) {
			await body(scene).getByRole("button", { name: "Sync rules" }).click();
			await expect(body(scene).getByText("When both systems change a record")).toBeVisible();
		},
		async NOT_RECONCILED(scene) {
			await shape(scene, GO_LIVE, (state) => {
				state.reconciled = false;
				state.sync_on = false;
			});
			await openStep(scene, "go_live", TITLES.go_live);
			await expect(body(scene).getByText("Sync can start only when the books match.")).toBeVisible();
		},
		async PICK_RECURRING(scene) {
			await body(scene).locator(".qbs-card", { hasText: "Recurring documents" }).locator("input[type=checkbox]").first().check();
			await next(scene).click();
			await expect(scene.page.locator(".modal.show").getByText("Stop this template in QuickBooks first.")).toBeVisible();
		},
	},
});
