// The signed-in person, from GET /api/session. Without a session the browser goes to sign-in and comes back to
// the same page; any other failure shows the Error state with "Try again".
import { defineStore } from "pinia";
import { ref } from "vue";

import { api } from "@/api/client";

export interface Person {
  name: string;
  permissions: ReadonlySet<string>;
  hrflowAreas: readonly string[];
  hrflowUrl: string | null;
}

export type SessionStatus = "loading" | "ready" | "signing-in" | "error";

/** The sign-in address for the page now open (the backend accepts only paths under /contracts and /desk). */
export function signInAddress(location: Location = window.location): string {
  return `/api/session/start?${new URLSearchParams({ next: location.pathname + location.search })}`;
}

export const useSession = defineStore("session", () => {
  const status = ref<SessionStatus>("loading");
  const person = ref<Person | null>(null);

  async function load(): Promise<void> {
    status.value = "loading";
    try {
      const { data, response } = await api.GET("/api/session");
      if (response.status === 401) {
        status.value = "signing-in";
        window.location.assign(signInAddress());
        return;
      }
      if (!data) {
        status.value = "error";
        return;
      }
      person.value = {
        name: data.name,
        permissions: new Set(data.permissions),
        hrflowAreas: data.hrflow_areas,
        hrflowUrl: data.hrflow_url ?? null,
      };
      status.value = "ready";
    } catch {
      status.value = "error";
    }
  }

  return { status, person, load };
});
