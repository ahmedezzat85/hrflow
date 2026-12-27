// The browser's client for the Support API. Its types are generated from the backend's OpenAPI schema
// (npm run api:schema && npm run api:generate); `npm run api:check` fails when they are out of date.
// Same hostname as the pages, so requests are same-origin and carry no other site's credentials.
import createClient, { type Middleware } from "openapi-fetch";

import type { paths } from "./schema";

export const api = createClient<paths>({ baseUrl: "/", credentials: "same-origin" });

/** Headers of a request that is not a person's action (it does not move their last action). */
export const BACKGROUND = { "X-Background-Refresh": "1" } as const;

/** What an answer says about sign-in (SIGN-3c). A refused permission (403) is the screen's own business. */
export type SignInAnswer = "ok" | "signed-out" | "unavailable";

const listeners = new Set<(answer: SignInAnswer) => void>();

export function onSignInAnswer(listener: (answer: SignInAnswer) => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

async function detailOf(response: Response): Promise<string> {
  try {
    const body: unknown = await response.clone().json();
    return typeof body === "object" && body !== null && "detail" in body ? String(body.detail) : "";
  } catch {
    return "";
  }
}

const signInWatch: Middleware = {
  async onResponse({ response }) {
    let answer: SignInAnswer | null = null;
    if (response.ok) answer = "ok";
    else if (response.status === 401) answer = "signed-out";
    else if (response.status === 503 && (await detailOf(response)) === "sign-in unavailable") answer = "unavailable";
    if (answer) for (const listener of listeners) listener(answer);
    return undefined;
  },
};

api.use(signInWatch);
