import type { AnyFlow } from "../flow";
import setup from "./setup";
import workspace from "./workspace";
import monitorLoad from "./monitor-load";
import monitor from "./monitor";
import review from "./review";
import formBadge from "./form-badge";
import reconciliation from "./reconciliation";
import connection from "./connection";
import apiLog from "./api-log";

/** Canvas order: the order a new customer meets the screens. */
export const flows: AnyFlow[] = [setup, workspace, monitorLoad, monitor, review, formBadge, reconciliation, connection, apiLog];
