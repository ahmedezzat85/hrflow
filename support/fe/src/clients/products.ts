// Words for a product line (CLI-6).
import { t } from "@/i18n";

import { longDate } from "./client";

export const boughtText = (bought: string): string =>
  t(bought === "distributor" ? "client.aDistributor" : bought === "direct" ? "client.direct" : "client.notSet");

/** "2026-03-14" -> "14 March 2026". Read as a day of this computer, so that no time zone moves it. */
export const dateText = (day: string): string => (day ? longDate(`${day}T00:00:00`) : "");

const written = (day: string, options: Intl.DateTimeFormatOptions): string =>
  new Intl.DateTimeFormat("en-GB", options).format(new Date(`${day}T00:00:00`));
/** "2024-03-12" -> "March 2024". */
export const monthText = (day: string): string => written(day, { month: "long", year: "numeric" });
/** "2026-07-01" -> "1 Jul 2026". */
export const shortDay = (day: string): string => written(day, { day: "numeric", month: "short", year: "numeric" });
