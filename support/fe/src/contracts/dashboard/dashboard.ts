// What the start page says about each line of "Needs attention". The server decides which lines there are.
import type { RouteLocationRaw } from "vue-router";

import type { components } from "@/api/schema";
import { t, type TextKey } from "@/i18n";

import { dateText, moneyText } from "../contract";

export type Dashboard = components["schemas"]["Dashboard"];
export type Item = components["schemas"]["AttentionItem"];
export const SHOWN = ["covered", "not_covered", "ending"] as const;
export type Show = (typeof SHOWN)[number];

const OCHRE = "bg-fv-area-ochre-bg text-fv-area-ochre-ink";
const BLUE = "bg-fv-area-blue-bg text-fv-area-blue-ink";
const RED = "bg-fv-area-danger-bg text-fv-area-danger-ink";
const BLUE_KINDS = ["released_unpaid", "cloud_to_confirm", "no_invoice"];
const RED_KINDS = ["refused", "payment_reversed"];

export function chip(item: Item): { text: string; colour: string } {
  const kind: string = item.kind;
  if (kind === "cloud_to_confirm" && item.days) return { text: t("dashboard.kind.cloud_to_confirm"), colour: RED };
  if (kind !== "ending") {
    const colour = RED_KINDS.includes(kind) ? RED : BLUE_KINDS.includes(kind) ? BLUE : OCHRE;
    return { text: t(`dashboard.kind.${kind}` as TextKey), colour };
  }
  const days = item.days ?? 0;
  const key = days === 0 ? "dashboard.endsToday" : days === 1 ? "dashboard.endsOne" : "dashboard.endsMany";
  return { text: t(key, { days: String(days) }), colour: OCHRE };
}

/** The line under the chip. */
export function when(item: Item, today: string): string {
  const kind: string = item.kind;
  if (kind === "ending") return t("dashboard.noRenewal");
  if (kind === "no_invoice") return t("dashboard.waitsPayment");
  if (kind === "refused") return item.note ?? "";
  if (kind === "payment_reversed" && item.amount && item.currency && item.on) {
    return t("dashboard.reversedOn", { amount: moneyText(item.amount, item.currency), date: dateText(item.on, "long") });
  }
  if (kind === "cloud_to_confirm" && item.days) {
    return t(item.days === 1 ? "dashboard.lateOne" : "dashboard.lateMany", { days: String(item.days) });
  }
  if (!item.on) return item.by ?? "";
  const on = item.on === today ? t("dashboard.today") : dateText(item.on, "long");
  if (kind === "released_unpaid") return t("dashboard.released", { date: dateText(item.on, "long") });
  if (kind === "cloud_to_confirm") return t("dashboard.answerBy", { date: dateText(item.on, "long") });
  return item.by ? t("dashboard.byOn", { by: item.by, on }) : on;
}

/** Under the client's name: the contract and what of it, or the sites of cover without a contract. */
export function about(item: Item): string[] {
  const kind: string = item.kind;
  const sites = item.sites.length > 1 ? t("dashboard.sites", { count: String(item.sites.length) }) : "";
  if (!item.number) {
    const what = kind === "cloud_to_confirm" ? t("dashboard.cloud") : t("dashboard.without");
    return [sites || (item.sites[0] ?? ""), what].filter(Boolean);
  }
  const lines = item.lines > 1 ? t("dashboard.lines", { count: String(item.lines) }) : "";
  return [item.number, kind === "follow_up" ? t("dashboard.deal") : sites || lines].filter(Boolean);
}

export function action(item: Item): { label: string; to: RouteLocationRaw } {
  const kind: string = item.kind;
  const label = kind === "release_asked" ? t("dashboard.answer")
    : kind === "ending" && item.agreement_id ? t("dashboard.renew")
      : kind === "refused" ? t("billing.seeWhy") : t("dashboard.open");
  if (kind === "cloud_to_confirm" || kind === "import_asked") return { label, to: { name: "contracts-waiting" } };
  const to = item.agreement_id
    ? { name: "contracts-contract", params: { id: item.agreement_id } }
    : { name: "contracts-client", params: { id: item.client_id } };
  return { label, to };
}
