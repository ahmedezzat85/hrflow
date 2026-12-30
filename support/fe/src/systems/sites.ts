// How the list of sites is filtered and what each row says (SYS-2b, SYS-5a). The server sends every site once; the
// numbers on the tabs and the rows come from the same data.
import type { components } from "@/api/schema";
import { shownCover, type Shown } from "@/clients/cover";
import { t } from "@/i18n";

export type SiteList = components["schemas"]["SiteList"];
export type SiteRow = components["schemas"]["SiteRow"];
export type ListedProduct = components["schemas"]["ListedProduct"];
export type ListedSystem = components["schemas"]["ListedSystem"];

export type CoverGroup = "covered" | "partly" | "none";
/** The "version" filter's value for systems with no recorded version. */
export const UNRECORDED = "unrecorded";

export interface Filters {
  text: string;
  product: string; // empty: any
  release: string; // empty: any; only with a product
  cover: "" | CoverGroup;
  behind: boolean;
}

export const NO_FILTERS: Filters = { text: "", product: "", release: "", cover: "", behind: false };

/** For comparing names: without case, accents, Arabic vowel marks and hamza, and the two look-alike letters. */
export const plain = (value: string): string => value.normalize("NFKD").replace(/\p{M}|ـ/gu, "")
  .replace(/ة/g, "ه").replace(/ى/g, "ي").toLocaleLowerCase().trim();

/** The systems a row speaks of: all, or those of the chosen product and version. */
export const chosen = (site: SiteRow, filters: Filters): ListedSystem[] => site.systems.filter((one) =>
  (!filters.product || one.product_id === filters.product)
  && (!filters.release || (one.release_id ?? UNRECORDED) === filters.release));

const lines = (site: SiteRow, filters: Filters) =>
  site.products.filter((one) => !filters.product || one.product_id === filters.product);

/** Work can start under a cloud cover that waits to be confirmed, so it counts as covered here. */
const works = (result: string): boolean => result === "covered" || result === "to_confirm";

export function coverGroup(site: SiteRow, filters: Filters): CoverGroup {
  const found = lines(site, filters);
  const covered = found.filter((one) => works(one.cover.result)).length;
  return covered === found.length ? "covered" : covered ? "partly" : "none";
}

export function coverShown(site: SiteRow, filters: Filters): Shown {
  const found = lines(site, filters);
  const group = coverGroup(site, filters);
  const open = found.filter((one) => !works(one.cover.result));
  if (group === "partly") {
    const first = open[0]!;
    const covered = t("siteList.ofProducts", { covered: String(found.length - open.length), total: String(found.length) });
    return { label: t("siteList.partly"), tone: "warning", icon: "clock",
      detail: `${covered} · ${first.product_name}: ${shownCover(first.cover).detail}` };
  }
  // All alike: the one to look at first is a cover to confirm, else the one that ends soonest.
  const first = found.find((one) => one.cover.result === "to_confirm")
    ?? [...found].sort((a, b) => (a.cover.covered_until ?? "9999").localeCompare(b.cover.covered_until ?? "9999"))[0]!;
  const shown = shownCover(first.cover);
  // Not covered, with several products: say which one the reason is about.
  return group === "none" && found.length > 1 ? { ...shown, detail: `${first.product_name}: ${shown.detail}` } : shown;
}

export function matching(sites: SiteRow[], filters: Filters): SiteRow[] {
  const typed = plain(filters.text);
  return sites.filter((site) => {
    const systems = chosen(site, filters);
    return systems.length > 0
      && (!filters.behind || systems.some((one) => one.behind))
      && (!filters.cover || coverGroup(site, filters) === filters.cover)
      && (!typed || [site.client_name, site.client_name_ar, site.name, site.city ?? site.client_city]
        .some((value) => value && plain(value).includes(typed)));
  });
}
