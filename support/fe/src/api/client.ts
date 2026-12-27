// The browser's client for the Support API. Its types are generated from the backend's OpenAPI schema
// (npm run api:schema && npm run api:generate); `npm run api:check` fails when they are out of date.
// Same hostname as the pages, so requests are same-origin and carry no other site's credentials.
import createClient from "openapi-fetch";

import type { paths } from "./schema";

export const api = createClient<paths>({ baseUrl: "/", credentials: "same-origin" });
