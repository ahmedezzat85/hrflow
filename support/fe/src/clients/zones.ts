// Time zones in words: "Africa/Cairo" -> "Cairo", with the offset "Cairo (UTC+02:00)".
import type { components } from "@/api/schema";

export type TimeZone = components["schemas"]["TimeZone"];

export const zoneName = (id: string): string => id.split("/").slice(id.includes("/") ? 1 : 0).join(", ").replaceAll("_", " ");

function offset(minutes: number): string {
  const two = (n: number) => String(n).padStart(2, "0");
  const plain = Math.abs(minutes);
  return `UTC${minutes < 0 ? "-" : "+"}${two(Math.floor(plain / 60))}:${two(plain % 60)}`;
}

/** The list to choose from. `stored` is always in it: an old zone may not be in the list any more, or the list did not load. */
export function zoneOptions(zones: TimeZone[], stored: string[]): { value: string; label: string }[] {
  const options = zones.map((zone) => ({ value: zone.id, label: `${zoneName(zone.id)} (${offset(zone.offset_minutes)})` }));
  for (const id of new Set(stored)) if (id && !zones.some((zone) => zone.id === id)) options.push({ value: id, label: zoneName(id) });
  return options.sort((a, b) => a.label.localeCompare(b.label));
}
