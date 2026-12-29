// How the import preview (CON-9a) writes a row. The server decides every status; nothing is decided here.
import type { components } from "@/api/schema";
import { t, type TextKey } from "@/i18n";

export type Preview = components["schemas"]["PreviewAnswer"];
export type Row = components["schemas"]["Row"];
export type Choice = components["schemas"]["Choice"];
export type Saved = components["schemas"]["ImportAnswer"];

export const NEW_CLIENT = "new";
export const MAX_FILE_BYTES = 5 * 1024 * 1024;

const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const day = (iso: string) => DAY.format(new Date(iso));

/** "1 Jul 2026 to 30 Jun 2027", "from 3 Mar 2026", "until 30 Jun 2027", or that the start date is missing. */
export function dates(row: Row): string {
  // The server says when a needed start date is empty; one that cannot be read, or is not needed, is not "empty".
  if (row.problems.some((p) => p.message === "Start date is missing")) return t("import.startEmpty");
  if (row.start_date && row.end_date) return t("import.range", { start: day(row.start_date), end: day(row.end_date) });
  if (row.start_date) return t("import.from", { start: day(row.start_date) });
  if (row.end_date) return t("import.until", { end: day(row.end_date) });
  return "";
}

/** The last day of grace the file asks for. */
export function grace(row: Row): string {
  return row.situation_key === "grace" && row.grace_end_date
    ? t("import.graceThrough", { date: day(row.grace_end_date) }) : "";
}

const NO_PRICE = ["cloud", "free", "free_first_year"];

/** "EGP 90,000". The amount stays text, so that no digit is lost. */
export function price(row: Row): string {
  if (row.amount === null) return NO_PRICE.includes(row.situation_key ?? "") ? t("import.noPrice") : "";
  const [whole = "", cents = ""] = row.amount.split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+$)/g, ",");
  return `${row.currency ?? ""} ${grouped}${/[1-9]/.test(cents) ? `.${cents.padEnd(2, "0")}` : ""}`.trim();
}

/** The second line under "Not covered yet". */
const UNTIL: Record<string, TextKey> = {
  hrflow_invoice: "import.untilInvoice", part_paid: "import.untilPaid", not_invoiced: "import.untilInvoiced",
};

export function statusNotes(row: Row): string[] {
  const until = row.status === "not_covered_yet" ? UNTIL[row.situation_key ?? ""] : undefined;
  const own = row.status === "already_here" ? [t("import.skipped")] : until ? [t(until)] : [];
  return [...own, ...row.notes];
}

/** A problem as a short label (its first sentence) and what follows it, with the column when the label lacks it. */
export function problem({ column, message }: Row["problems"][number]): { label: string; more: string } {
  const [, label = message, rest = ""] = /^(.*?)\.\s+(.*)$/s.exec(message) ?? [];
  const named = column && !label.toLowerCase().includes(column.toLowerCase()) ? column : "";
  return { label, more: [named, rest].filter(Boolean).join(" · ") };
}

/** What tells a client option apart: its city, and for two of one name and city also when it was added, its sites
 * and the start of its ID. */
export function optionNote(o: Choice["options"][number]): string {
  const parts = [o.city ? t("import.cityInHrflow", { city: o.city }) : t("import.inHrflow")];
  if (o.code) {
    if (o.added) parts.push(t("import.added", { date: day(o.added) }));
    if (o.sites?.length) {
      const more = o.sites.length > 3 ? ` +${o.sites.length - 3}` : "";
      parts.push(t("import.sites", { names: `${o.sites.slice(0, 3).join(", ")}${more}` }));
    }
    parts.push(t("import.code", { code: o.code }));
  }
  return parts.join(" · ");
}

/** "2", "2 and 3", "2, 3 and 7". */
export function rowList(rows: number[]): string {
  return listed(rows.map(String));
}

/** "A", "A and B", "A, B and C". */
export function listed(items: string[]): string {
  const all = [...items];
  const last = all.pop() ?? "";
  return all.length ? t("import.and", { first: all.join(", "), last }) : last;
}

/** The file's content in base64, as the preview takes it. */
export function base64Of(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1] ?? "");
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}
