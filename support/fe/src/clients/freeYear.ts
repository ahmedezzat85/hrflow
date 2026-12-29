// Starting the free first year on a product line (CON-11). The rules are the backend's; the date shown before saving
// follows the same one, and the server has the last word.
import type { LineCover } from "./cover";

/** The last day: the day before the same date a year later. Installed on 29 February, it ends on 28 February. */
export function freeYearEnd(start: string): string {
  const [year = 0, month = 0, day = 0] = start.split("-").map(Number);
  // 29 February rolls over to 1 March in a year that has none.
  return new Date(Date.UTC(year + 1, month - 1, day - 1)).toISOString().slice(0, 10);
}

/** A line that has no cover and, as far as the page knows, never had any. */
export const mayHaveFreeYear = (cover: LineCover | undefined): boolean =>
  cover?.reason_code === "none" && !cover.in_subscription;
