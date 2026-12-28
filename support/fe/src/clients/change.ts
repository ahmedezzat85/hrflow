// Saving a change to a client. Each names the version the person saw; the API refuses it when someone saved after that.
import type { components } from "@/api/schema";
import { t } from "@/i18n";

import type { ClientPage } from "./client";

export type SavedByOther = components["schemas"]["ChangedByOther"];
/** `client`: saved, and as it is now. `other`: someone else was first. `problem`: why it was not saved. */
export type Outcome = { client: ClientPage } | { other: SavedByOther } | { problem: string };

interface Answer { data?: ClientPage; error?: unknown; response: Response }

export async function outcome(asked: Promise<Answer>): Promise<Outcome> {
  try {
    const { data, error, response } = await asked;
    if (data) return { client: data };
    if (response.status === 409) return { other: error as SavedByOther };
    if (response.status === 422) return { problem: t("client.nameNeeded") };
    if (response.status === 403) return { problem: t("client.notAllowed") };
    if (response.status === 404) return { problem: t("client.gone") };
  } catch {
    // No answer: the same as an error of the server.
  }
  return { problem: t("client.failed") };
}
