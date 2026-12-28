// Words for a product line (CLI-6).
import { t } from "@/i18n";

import { longDate } from "./client";

export const boughtText = (bought: string): string =>
  t(bought === "distributor" ? "client.aDistributor" : bought === "direct" ? "client.direct" : "client.notSet");

/** "2026-03-14" -> "14 March 2026". Read as a day of this computer, so that no time zone moves it. */
export const dateText = (day: string): string => (day ? longDate(`${day}T00:00:00`) : "");
