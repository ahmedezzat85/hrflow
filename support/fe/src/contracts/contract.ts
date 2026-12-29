// How the contract screens write dates, money and statuses. Money stays text: never a float.
import type { components } from "@/api/schema";
import { t } from "@/i18n";

export type ContractList = components["schemas"]["ContractList"];
export type ListRow = components["schemas"]["ListRow"];
export type ContractPage = components["schemas"]["ContractPage"];
export type ContractLine = components["schemas"]["ContractLine"];
export const TABS = ["proposed", "agreed", "active", "ended", "lost", "cancelled"] as const;
export type Status = (typeof TABS)[number];

export const STATUS_CHIP: Record<Status, string> = {
  proposed: "bg-fv-area-blue-bg text-fv-area-blue-ink",
  agreed: "bg-fv-area-ochre-bg text-fv-area-ochre-ink",
  active: "bg-fv-area-green-bg text-fv-area-green-ink",
  ended: "border border-fv-line text-ink-muted",
  lost: "bg-fv-area-danger-bg text-fv-area-danger-ink",
  cancelled: "bg-fv-area-danger-bg text-fv-area-danger-ink",
};

/** "2027-06-30" -> "30 Jun 2027", or with the month in full. The same day in every time zone. */
export function dateText(day: string, month: "short" | "long" = "short"): string {
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month, year: "numeric", timeZone: "UTC" })
    .format(new Date(`${day}T00:00:00Z`));
}

/** "EGP 54000.00" -> "EGP 54,000"; piastres show only when there are some. */
export function moneyText(amount: string, currency: string): string {
  const [whole = "0", part = ""] = amount.split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${currency} ${grouped}${/[1-9]/.test(part) ? `.${part.padEnd(2, "0")}` : ""}`;
}

export function siteSummary(sites: readonly string[]): string {
  if (sites.length === 0) return t("contractList.noSite");
  return sites.length === 1 ? sites[0]! : t("contractList.sites", { count: String(sites.length) });
}

/** A period as far as it is set: a deal may have only one of its dates, or none. */
export function periodText(start: string | null, end: string | null): string {
  if (start && end) return t("contractPage.dates", { start: dateText(start), end: dateText(end) });
  if (start) return t("contractPage.from", { start: dateText(start) });
  return end ? t("contractPage.until", { end: dateText(end) }) : "";
}

/** The terms of a contract, on its page and in its quick view. `client`: the id to link a name to. */
export function contractFacts(c: ContractPage): { label: string; value: string; client?: string | null; wide?: boolean; sla?: boolean }[] {
  const closed = c.status === "lost" || c.status === "cancelled";
  const person = (id: string | null, name: string | null) =>
    name ?? t(id ? "contractPage.unknownName" : "contractPage.notSet");
  return [
    { label: t("contractPage.total"),
      value: c.total === null ? t("contractList.notPriced") : moneyText(c.total, c.currency) },
    { label: t("contractPage.payer"), value: c.billed_to_name ?? t("contractPage.notChosen"),
      client: c.billed_to_id },
    { label: t("contractPage.owner"), value: person(c.owner_id, c.owner_name) },
    ...(c.status === "proposed"
      ? [{ label: t("contractPage.followUp"),
           value: c.follow_up_on ? dateText(c.follow_up_on, "long") : t("contractPage.notSet") }]
      : []),
    ...(["proposed", "agreed", "active"].includes(c.status)
      ? [{ label: t("contractPage.sla"), value: c.sla_policy_name ?? t("contractPage.notSet"), sla: true }]
      : []),
    ...(closed && c.closed_reason && c.closed_on
      ? [{ label: t("contractPage.why"), wide: true,
           value: t("contractPage.whyBy", { reason: c.closed_reason, date: dateText(c.closed_on, "long"),
                                            name: c.closed_by_name ?? t("contractPage.unknownName") }) }]
      : []),
  ];
}
