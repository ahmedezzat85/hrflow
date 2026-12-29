// Small helpers of the client screens.
import type { components } from "@/api/schema";

export type ClientRow = components["schemas"]["ClientRow"];
/** What a screen needs to know of a chosen client. */
export type Chosen = Pick<ClientRow, "id" | "name" | "archived">;
export type ClientPage = components["schemas"]["ClientPage"];

// Words that say what a place is, not which one it is.
const SKIPPED = new Set(["al", "the", "مستشفى", "مستشفي", "عيادة", "مركز", "معمل"]);

/** "Cedar Gate Hospital" -> "CG", "Al Noor Clinic" -> "NC". An Arabic name gives one letter: two would join up. */
export function clientInitials(name: string): string {
  const words = name.split(/[\s-]+/).filter((w) => /[\p{L}\p{N}]/u.test(w));
  const telling = words.filter((w) => !SKIPPED.has(w.toLowerCase()));
  const letters = (telling.length > 0 ? telling : words).map((w) => w.replace(/^ال(?=..)/, "").match(/[\p{L}\p{N}]/u)?.[0] ?? "");
  const first = letters[0] ?? "?";
  return /\p{Script=Arabic}/u.test(first) ? first : (first + (letters[1] ?? "")).toUpperCase();
}

/** The typed text is (part of) a phone number: the rule of typed_phone in be/app/clients/search_text.py. */
export function isPhone(typed: string): boolean {
  const plain = typed.normalize("NFKC");
  return /^[\p{Nd}\s+()./\p{Pd}\p{Cf}]*$/u.test(plain) && (plain.match(/\p{Nd}/gu)?.length ?? 0) >= 3;
}

/** Enough letters to be the name of a new client, or to look for similar ones. */
export function isName(typed: string): boolean {
  return (typed.match(/\p{L}/gu)?.length ?? 0) >= 2;
}

/** The name in parts, with the typed text marked where the name holds it as typed. */
export function matchParts(name: string, typed: string): { text: string; hit: boolean }[] {
  const lower = name.toLowerCase();
  const at = typed && lower.length === name.length ? lower.indexOf(typed.toLowerCase()) : -1;
  if (at < 0) return [{ text: name, hit: false }];
  const end = at + typed.length;
  return [
    { text: name.slice(0, at), hit: false },
    { text: name.slice(at, end), hit: true },
    { text: name.slice(end), hit: false },
  ].filter((part) => part.text);
}

export function longDate(iso: string): string {
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "long", year: "numeric" }).format(new Date(iso));
}
