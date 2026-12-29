// What the client page shows of cover (CON-3b). The answer is the backend's (CON-3a); only its words are chosen here.
import type { components } from "@/api/schema";
import { t } from "@/i18n";

import { dateText } from "./products";

export type ClientCover = components["schemas"]["ClientCover"];
export type LineCover = components["schemas"]["LineCover"];
export type CoverGroup = "not_covered" | "to_confirm" | "covered";
export type CoverFilter = "all" | CoverGroup;

/** The tab a line belongs to: "starts later" and "not covered yet" are not covered today. */
export const coverGroup = (cover: LineCover): CoverGroup =>
  cover.result === "covered" || cover.result === "to_confirm" ? cover.result : "not_covered";

export interface Shown {
  label: string;
  detail: string;
  tone: "success" | "warning" | "danger" | "info";
  icon: "check" | "close" | "info" | "clock";
}

function what(cover: LineCover): string {
  // The number comes only to a person who may read contracts.
  if (cover.kind === "annual") {
    return cover.agreement_number ? t("cover.contract", { number: cover.agreement_number }) : t("cover.annual");
  }
  if (cover.kind === "cloud") return t("cover.cloud");
  if (cover.kind === "free") return t("cover.free");
  if (cover.kind === "free_first_year") return t("cover.freeYear");
  return cover.kind === "grace" ? t("cover.grace") : "";
}

const day = (iso: string | null | undefined): string => dateText(iso ?? "");

function activeText(cover: LineCover): string {
  const values = { what: what(cover), date: day(cover.covered_until) };
  if (!cover.covered_until) return t("cover.noEnd", values);
  return t(cover.kind === "free" ? "cover.untilComma" : "cover.until", values);
}

function detail(cover: LineCover): string {
  const name = what(cover);
  switch (cover.reason_code) {
    case "active": return activeText(cover);
    case "to_confirm": return t("cover.workCanStart");
    case "waits_release": return t("cover.waitsRelease", { what: name });
    case "waits_manager": return t("cover.waitsManager", { what: name });
    case "not_yet_covered": return t("cover.coversFrom", { what: name, date: day(cover.starts_on) });
    case "starts_later": return t("cover.startsFrom", { what: name, date: day(cover.starts_on) });
    case "ended": return t("cover.ended", { what: name, date: day(cover.ended_on) });
    case "never_started": return t("cover.neverStarted", { what: name, date: day(cover.ended_on) });
    case "refused": return t("cover.refused", { what: name, date: day(cover.refused_on) });
    case "free_year_over": return t("cover.freeYearOver");
    case "installation_chargeable": return t("cover.chargeable", { what: name });
    default: return t("cover.none");
  }
}

export function shownCover(cover: LineCover): Shown {
  const text = detail(cover);
  if (cover.result === "covered") {
    // Grace counts as covered, but it is running out: it looks like a warning.
    return cover.kind === "grace"
      ? { label: t("cover.covered"), detail: text, tone: "warning", icon: "clock" }
      : { label: t("cover.covered"), detail: text, tone: "success", icon: "check" };
  }
  if (cover.result === "to_confirm") return { label: t("cover.toConfirm"), detail: text, tone: "warning", icon: "clock" };
  if (cover.reason_code === "waits_release" || cover.reason_code === "waits_manager") {
    return { label: t("cover.notCoveredYet"), detail: text, tone: "warning", icon: "clock" };
  }
  if (cover.reason_code === "starts_later") {
    return { label: t("cover.startsLater"), detail: text, tone: "info", icon: "info" };
  }
  return { label: t("cover.notCovered"), detail: text, tone: "danger", icon: "close" };
}
