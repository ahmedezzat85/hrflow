// Moving a duplicate client (CON-12): what the server says, and what the right client's page says after a move.
import { ref } from "vue";

import type { components } from "@/api/schema";
import { t } from "@/i18n";

export type MovePreview = components["schemas"]["MovePreview"];
export type MoveOverlap = components["schemas"]["Overlap"];

/** Shown on the page of the client that now has everything, until that page is left. */
export const justMoved = ref<{ to: string; text: string } | null>(null);

// Why a move was refused (app/contracts/moving.py and app/clients/moving.py).
const REASONS: Record<string, () => string> = {
  "reason is needed": () => t("move.whyNeeded"),
  "site name is taken": () => t("move.siteNameTaken"),
  "already moved differently": () => t("move.alreadyMoved"),
  "client is archived": () => t("move.archivedNow"),
};

export function moveProblem(status: number, error: unknown): string {
  if (status === 403) return t("client.notAllowed");
  if (status === 404) return t("client.gone");
  if (status !== 422) return t("client.failed");
  const why = (error as { detail?: unknown } | undefined)?.detail;
  return (typeof why === "string" && REASONS[why]?.()) || t("move.refused");
}
