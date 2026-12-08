import { defineConfig, devices } from "@playwright/test";
import { resolve } from "node:path";

/**
 * Captures every UI state of the app as a screenshot, walking the machines
 * under `flows/`. Not a test suite: one run per flow, no retries.
 *
 * Env: BASE_URL (default the demo site), DESK_PWD (command line only),
 * CHROMIUM (a local chromium; default the cached headless shell).
 */
const baseURL = process.env.BASE_URL ?? "http://quickbooks-demo.localhost:8012";
const executablePath =
	process.env.CHROMIUM ??
	`${process.env.HOME}/Library/Caches/ms-playwright/chromium_headless_shell-1255/chrome-headless-shell-mac-arm64/chrome-headless-shell`;

// Workers load this file too: the run id comes from the main process through the environment.
process.env.UI_STATES_RUN ??= String(process.pid);

export const OUT_DIR = resolve(__dirname, "out");

export default defineConfig({
	testDir: __dirname,
	testMatch: /capture\.spec\.ts/,
	// One folder per run, so parallel runs do not clear each other's failure files.
	outputDir: resolve(__dirname, ".runs", process.env.UI_STATES_RUN),
	fullyParallel: true,
	retries: 0,
	// One flow at a time: parallel desk boots under load sometimes fail.
	workers: 1,
	timeout: 15 * 60_000,
	expect: { timeout: 15_000 },
	reporter: [["list"]],
	use: {
		baseURL,
		viewport: { width: 1440, height: 900 },
		actionTimeout: 15_000,
		navigationTimeout: 30_000,
		launchOptions: { executablePath },
	},
	projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } }],
});
