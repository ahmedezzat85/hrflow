// The steps of a deal (CON-1c): how a save is answered, and why one was refused (deals.py).
import type { components } from "@/api/schema";
import { t } from "@/i18n";

import type { ContractPage } from "./contract";

export type SavedByOther = components["schemas"]["ChangedByOther"];
export type Refused = components["schemas"]["DealRefused"];
export type Outcome = { ok: true } | { other: SavedByOther } | { refused: Refused } | { problem: string };

interface Answer {
  response: Response;
  error?: unknown;
}

export async function sent(asked: Promise<Answer>): Promise<Outcome> {
  try {
    const { response, error } = await asked;
    if (response.ok) return { ok: true };
    const detail = (error as { detail?: unknown } | undefined)?.detail;
    if (response.status === 409 && detail === "changed by someone else") return { other: error as SavedByOther };
    if (response.status === 422 && typeof detail === "string") return { refused: error as Refused };
    if (response.status === 403) return { problem: t("dealStep.notAllowed") };
  } catch {
    // No answer: the same as an error of the server.
  }
  return { problem: t("dealStep.failed") };
}

const REASONS: Record<string, () => string> = {
  "wrong status": () => t("dealStep.statusChanged"),
  "reason is needed": () => t("dealStep.lost.needed"),
  "owner and follow-up are needed": () => t("dealStep.ownerNeeded"),
  "owner cannot be chosen": () => t("dealStep.ownerNotChoice"),
  "product twice": () => t("dealStep.agree.productTwice"),
  "renewed cover changed": () => t("dealStep.agree.renewedChanged"),
  "cover has started": () => t("dealStep.back.started"),
  "already invoiced or paid": () => t("dealStep.back.billed"),
  "invoice asked": () => t("dealStep.back.asked"),
};

/** `page` names the products that stand in the way; a clash at another site of a joined one is named by its number. */
export function refusedText(refused: Refused, page: ContractPage): string {
  if (refused.detail === "already covered") {
    const names = (refused.clashes ?? []).map((clash) => {
      const line = page.lines.find((one) => one.product_id === clash.product_id && one.site_id === clash.site_id)
        ?? page.lines.find((one) => one.product_id === clash.product_id);
      const what = line ? t("dealStep.agree.atSite", { product: line.product_name, site: line.site_name }) : "";
      return [what, clash.number].filter(Boolean).join(", ");
    });
    return t("dealStep.agree.covered", { what: [...new Set(names)].join("; ") });
  }
  return REASONS[refused.detail]?.() ?? t("dealStep.failed");
}

/** The lines the deal has now: a line cancelled before it started is shown on the page, but is no part of a step. */
export const liveLines = (page: ContractPage) => page.lines.filter((line) => line.cover.note !== "line_cancelled");
