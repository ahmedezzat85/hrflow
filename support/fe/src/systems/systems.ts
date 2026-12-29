import type { components } from "@/api/schema";

export type SiteSystems = components["schemas"]["SiteSystems"];
export type System = components["schemas"]["System"];
export type ChoosableProduct = components["schemas"]["ChoosableProduct"];

/** Which site the panel is about, in the words already on the client's page. */
export interface SiteOf {
  id: string;
  name: string;
  clientName: string;
  city: string | null | undefined;
  archived: boolean; // the client
}
