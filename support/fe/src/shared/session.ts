// The signed-in person, from GET /api/session, and what the backend says about sign-in on every answer (SIGN-3c).
// - First load without a session: the browser goes to sign-in and comes back to the same page.
// - A session that ends later (401): the "You are signed out" screen; "Sign in" comes back to the same page.
// - No app permission left (403 on /api/session, at the first load or any later check): the No access screen.
// - Sign-in unavailable (503): the page stays, with what was typed; buttons that save are switched off until
//   sign-in is back. "Try again" and a check every 30 seconds ask again, marked as a background refresh.
// Any other failure of the first load shows the Error state with "Try again".
// Sign-out (SIGN-4b) ends the session here and shows a signed-out card in the page, so nothing signs in again
// by itself: "apps" (HRFlow stays signed in), "everywhere", or "here_only" (HRFlow did not answer).
import { defineStore } from "pinia";
import { computed, ref } from "vue";

import { api, BACKGROUND, onSignInAnswer, type SignInAnswer } from "@/api/client";

export interface Person {
  name: string;
  permissions: ReadonlySet<string>;
  hrflowAreas: readonly string[];
  hrflowUrl: string | null;
}

export type SessionStatus = "loading" | "ready" | "signing-in" | "signed-out" | "no-access" | "unavailable" | "error";
/** While the page is shown: "ok", "unavailable" (banner, saving off) or "back" (banner until the next page). */
export type SignInState = "ok" | "unavailable" | "back";
export type SignedOut = "apps" | "everywhere" | "here_only";

export const RECHECK_MS = 30_000;

/** The sign-in address that comes back to `next`, a path and query (the backend accepts only paths under
 *  /contracts and /desk). Without `next`, the page now open. */
export function signInAddress(next: string = window.location.pathname + window.location.search): string {
  return `/api/session/start?${new URLSearchParams({ next })}`;
}

function isSignInDown(error: unknown): boolean {
  return typeof error === "object" && error !== null && "detail" in error && error.detail === "sign-in unavailable";
}

export const useSession = defineStore("session", () => {
  const status = ref<SessionStatus>("loading");
  const person = ref<Person | null>(null);
  const signIn = ref<SignInState>("ok");
  const checking = ref(false);
  const signedOut = ref<SignedOut | null>(null);
  const hrflowUrl = ref<string | null>(null);
  const signingOut = ref(false);
  const signOutFailed = ref(false);
  let recheck: ReturnType<typeof setInterval> | null = null;

  /** Buttons that save something are switched off while this is true. */
  const savesBlocked = computed(() => signIn.value === "unavailable");

  function stopRecheck(): void {
    if (recheck !== null) clearInterval(recheck);
    recheck = null;
  }

  function note(answer: SignInAnswer): void {
    if (status.value !== "ready") return; // the first load decides by itself
    if (answer === "signed-out") {
      stopRecheck();
      signIn.value = "ok";
      status.value = "signed-out";
    } else if (answer === "unavailable") {
      signIn.value = "unavailable";
      if (recheck === null) recheck = setInterval(() => void check(), RECHECK_MS);
    } else if (answer === "ok" && signIn.value === "unavailable") {
      stopRecheck();
      signIn.value = "back";
    }
  }
  onSignInAnswer(note);

  function take(data: { name: string; permissions: string[]; hrflow_areas: string[]; hrflow_url?: string | null }) {
    person.value = {
      name: data.name,
      permissions: new Set(data.permissions),
      hrflowAreas: data.hrflow_areas,
      hrflowUrl: data.hrflow_url ?? null,
    };
  }

  async function load(): Promise<void> {
    status.value = "loading";
    try {
      const { data, error, response } = await api.GET("/api/session");
      if (response.status === 401) {
        status.value = "signing-in";
        window.location.assign(signInAddress());
        return;
      }
      if (response.status === 403) {
        status.value = "no-access";
        return;
      }
      if (response.status === 503 && isSignInDown(error)) {
        status.value = "unavailable";
        return;
      }
      if (!data) {
        status.value = "error";
        return;
      }
      take(data);
      status.value = "ready";
    } catch {
      status.value = "error";
    }
  }

  /** Asks again: "Try again", every 30 seconds while sign-in is unavailable, and on returning to the tab. Not a
   *  person's action. */
  async function check(): Promise<void> {
    if (checking.value) return;
    checking.value = true;
    try {
      const { data, response } = await api.GET("/api/session", { headers: BACKGROUND });
      if (status.value !== "ready") return;
      if (response.status === 403) {
        // No app permission left: the session has ended. Other APIs' 403s stay with their screens.
        stopRecheck();
        signIn.value = "ok";
        status.value = "no-access";
      } else if (data) take(data);
    } catch {
      // Still unreachable: the banner stays.
    } finally {
      checking.value = false;
    }
  }

  /** "Sign-in is back" is shown until the person opens another page. */
  function pageChanged(): void {
    if (signIn.value === "back") signIn.value = "ok";
  }

  /** Signs out here, or everywhere. A failed request leaves the person signed in and says so in the menu. */
  async function signOut(everywhere: boolean): Promise<void> {
    if (signingOut.value) return;
    signingOut.value = true;
    signOutFailed.value = false;
    try {
      const { data, response } = everywhere
        ? await api.POST("/api/session/end-everywhere")
        : await api.POST("/api/session/end");
      if (data) {
        finish(data.signed_out);
      } else if (response.status === 401) {
        finish(everywhere ? "here_only" : "apps"); // the session had already ended
      } else {
        signOutFailed.value = true;
      }
    } catch {
      signOutFailed.value = true;
    } finally {
      signingOut.value = false;
    }
  }

  function finish(kind: SignedOut): void {
    stopRecheck();
    signIn.value = "ok";
    hrflowUrl.value = person.value?.hrflowUrl ?? null;
    person.value = null;
    signedOut.value = kind;
    status.value = "signed-out";
  }

  return {
    status,
    person,
    signIn,
    checking,
    savesBlocked,
    signedOut,
    hrflowUrl,
    signingOut,
    signOutFailed,
    load,
    check,
    pageChanged,
    signOut,
  };
});
