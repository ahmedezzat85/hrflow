// What the version screens share (SYS-1).
import type { components } from "@/api/schema";

export type Release = components["schemas"]["ReleasedVersion"];
export type ProductVersions = components["schemas"]["ProductVersions"];
export type State = Release["state"];

export const STATE_CHIP = {
  current: "bg-fv-area-green-bg text-fv-area-green-ink",
  known_fault: "bg-fv-area-ochre-bg text-fv-area-ochre-ink",
  unsupported: "bg-fv-area-danger-bg text-fv-area-danger-ink",
};

/** Today in Cairo, where the company is: a release is not dated after it. */
export function today(now = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Cairo" }).format(now);
}
