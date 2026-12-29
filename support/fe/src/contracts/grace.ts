// The covers of a client that may get grace, or got it (CON-5a). The server decides which; only a manager is told.
import { computed, ref, watch } from "vue";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { useSession } from "@/shared/session";

export type GraceCover = components["schemas"]["GraceCover"];
export type ClientGrace = components["schemas"]["ClientGrace"];
/** A cover and the last day the server says its grace counts. */
export interface Given { cover: GraceCover; until: string }

/** Of the covers asked for, those the server's answer gives a day of grace; no other may be said to have one. */
export const givenIn = (asked: GraceCover[], after: ClientGrace | undefined): Given[] => asked.flatMap((cover) => {
  const until = after?.covers.find((one) => one.entitlement_id === cover.entitlement_id)?.given?.until;
  return until && until > cover.ends_on ? [{ cover, until }] : [];
});

/** One decision: the covers of one contract that end on one day, or one free first year. */
export const sameDecision = (one: GraceCover, all: GraceCover[]): GraceCover[] => (one.agreement_id === null
  ? [one]
  : all.filter((other) => other.agreement_id === one.agreement_id && other.ends_on === one.ends_on
      && !other.given === !one.given));

/** `of` names the client and changes whenever its cover may have; null while there is nothing to ask. */
export function useGrace(of: () => { client: string; stamp: string } | null) {
  const session = useSession();
  const may = computed(() => ["contracts.cover.release", "contracts.agreement.read"]
    .every((permission) => session.person?.permissions.has(permission)));
  const found = ref<ClientGrace | null>(null);
  const failed = ref(false);
  let asked = 0;

  async function read(): Promise<void> {
    const mine = ++asked;
    const client = may.value ? of()?.client : undefined;
    failed.value = false;
    if (!client) {
      found.value = null;
      return;
    }
    const { data } = await api.GET("/api/grace", { params: { query: { client_id: client } } })
      .catch(() => ({ data: undefined }));
    if (mine !== asked) return;
    found.value = data ?? null;
    failed.value = !data;
  }
  watch(() => (may.value ? JSON.stringify(of()) : ""), () => {
    found.value = null; // never a button for the client or the cover before
    void read();
  }, { immediate: true });

  return { found, failed, read };
}
