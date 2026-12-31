// What the shell shows: the apps on the left strip and each app's menu, from the person's permissions
// (GET /api/session). Showing is only a convenience: the backend checks every request again.
import type { TextKey } from "@/i18n";

export type AppId = "contracts" | "desk";
export type HrflowArea = "finance" | "payroll" | "hr" | "system";
export type IconName =
  | "contracts" | "desk" | "finance" | "payroll" | "hr" | "system" | "dashboard" | "renewals" | "billing"
  | "clients" | "distributors" | "import" | "settings" | "plus" | "tickets" | "faults" | "decisions" | "clock" | "bell";

/** A permission rule: true when the person may open the item. */
export type Rule = (perms: ReadonlySet<string>) => boolean;

const has = (key: string): Rule => (p) => p.has(key);
const anyOf = (...keys: string[]): Rule => (p) => keys.some((k) => p.has(k));
const allOf = (...keys: string[]): Rule => (p) => keys.every((k) => p.has(k));
const anyWith = (prefix: string): Rule => (p) => [...p].some((k) => k.startsWith(prefix));

/** The whole app: the same rule as the backend's require_app ("any permission of the app"). */
export const APP_RULES: Record<AppId, Rule> = { contracts: anyWith("contracts."), desk: anyWith("desk.") };

export interface StripEntry {
  id: AppId | HrflowArea;
  labelKey: TextKey;
  icon: IconName;
  href: string;
  /** True for HRFlow's areas: they open HRFlow, not this service. */
  external: boolean;
}

const STRIP_ORDER: { id: AppId | HrflowArea; labelKey: TextKey }[] = [
  { id: "contracts", labelKey: "apps.contracts" },
  { id: "desk", labelKey: "apps.desk" },
  { id: "finance", labelKey: "apps.finance" },
  { id: "payroll", labelKey: "apps.payroll" },
  { id: "hr", labelKey: "apps.hr" },
  { id: "system", labelKey: "apps.system" },
];
const HRFLOW_AREAS: readonly string[] = ["finance", "payroll", "hr", "system"];

/** HRFlow's address when it is a plain http(s) origin, else null (then the HRFlow areas are hidden). */
export function hrflowOrigin(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    const u = new URL(url);
    return u.protocol === "https:" || u.protocol === "http:" ? u.origin : null;
  } catch {
    return null;
  }
}

/** The strip: Contracts and Support Desk as permitted, then HRFlow's areas the token names, when HRFlow's
 * address is known. */
export function stripEntries(perms: ReadonlySet<string>, areas: readonly string[], hrflowUrl: string | null)
  : StripEntry[] {
  const origin = hrflowOrigin(hrflowUrl);
  const shown: StripEntry[] = [];
  for (const { id, labelKey } of STRIP_ORDER) {
    if (id === "contracts" || id === "desk") {
      if (APP_RULES[id](perms)) shown.push({ id, labelKey, icon: id, href: appHome(id, perms), external: false });
    } else if (origin && HRFLOW_AREAS.includes(id) && areas.includes(id)) {
      shown.push({ id, labelKey, icon: id, href: `${origin}/#/${id}`, external: true });
    }
  }
  return shown;
}

export interface MenuItem {
  /** Route name, and the path below the app's base. */
  name: string;
  path: string;
  labelKey: TextKey;
  icon: IconName;
  rule: Rule;
  group?: "directory" | "setup";
  /** Shown as the app's main button (Support Desk's "New ticket"). */
  primary?: boolean;
}

const contractsRead = anyWith("contracts.");

export const MENUS: Record<AppId, MenuItem[]> = {
  contracts: [
    { name: "contracts-home", path: "", labelKey: "menu.dashboard", icon: "dashboard", rule: contractsRead },
    { name: "contracts-list", path: "contracts", labelKey: "menu.contracts", icon: "contracts",
      rule: has("contracts.agreement.read") },
    { name: "contracts-renewals", path: "renewals", labelKey: "menu.renewals", icon: "renewals",
      rule: has("contracts.agreement.read") },
    { name: "contracts-waiting", path: "waiting", labelKey: "menu.toConfirm", icon: "clock",
      rule: allOf("contracts.cover.release", "contracts.client.read", "contracts.agreement.read") },
    { name: "contracts-decisions", path: "decisions", labelKey: "menu.managerDecisions", icon: "decisions",
      rule: allOf("contracts.cover.release", "contracts.agreement.read") },
    { name: "contracts-billing", path: "billing", labelKey: "menu.billing", icon: "billing",
      rule: has("contracts.agreement.read") },
    { name: "contracts-clients", path: "clients", labelKey: "menu.clients", icon: "clients",
      rule: has("contracts.client.read"), group: "directory" },
    { name: "contracts-distributors", path: "distributors", labelKey: "menu.distributors", icon: "distributors",
      rule: has("contracts.client.read"), group: "directory" },
    { name: "contracts-import", path: "import", labelKey: "menu.import", icon: "import",
      rule: has("contracts.agreement.write"), group: "setup" },
    { name: "contracts-settings", path: "settings", labelKey: "menu.settings", icon: "settings",
      rule: anyOf("contracts.agreement.read", "contracts.client.write", "contracts.sla.manage",
        "contracts.trusted_client.manage", "desk.release.manage"),
      group: "setup" },
  ],
  desk: [
    { name: "desk-new", path: "new", labelKey: "menu.newTicket", icon: "plus", rule: has("desk.ticket.write"),
      primary: true },
    { name: "desk-home", path: "", labelKey: "menu.tickets", icon: "tickets", rule: has("desk.ticket.read") },
    { name: "desk-sites", path: "sites", labelKey: "menu.sites", icon: "clients", rule: has("desk.ticket.read") },
    { name: "desk-faults", path: "faults", labelKey: "menu.faults", icon: "faults", rule: has("desk.ticket.read") },
    { name: "desk-decisions", path: "decisions", labelKey: "menu.decisions", icon: "decisions",
      rule: anyOf("contracts.unpaid.read", "contracts.cover.release") },
    { name: "desk-settings", path: "settings", labelKey: "menu.settings", icon: "settings",
      rule: anyOf("desk.release.manage", "contracts.trusted_client.manage"), group: "setup" },
  ],
};

/** Pages that are in no menu. `menu`: the menu item shown as open meanwhile. */
export const PAGES: Record<AppId, (MenuItem & { menu?: string })[]> = {
  contracts: [
    { name: "contracts-client", path: "clients/:id", labelKey: "client.title", icon: "clients",
      rule: has("contracts.client.read"), menu: "contracts-clients" },
    { name: "contracts-distributor", path: "distributors/:id", labelKey: "menu.distributors", icon: "distributors",
      rule: has("contracts.client.read"), menu: "contracts-distributors" },
    { name: "contracts-contract", path: "contracts/:id", labelKey: "menu.contracts", icon: "contracts",
      rule: has("contracts.agreement.read"), menu: "contracts-list" },
  ],
  desk: [
    { name: "desk-ticket", path: "tickets/:id", labelKey: "ticket.page", icon: "tickets",
      rule: has("desk.ticket.read"), menu: "desk-home" },
    { name: "desk-fault", path: "faults/:id", labelKey: "menu.faults", icon: "faults",
      rule: has("desk.ticket.read"), menu: "desk-faults" },
    { name: "desk-notices", path: "notifications", labelKey: "notices.page", icon: "bell",
      rule: has("desk.ticket.read") },
    { name: "desk-client", path: "clients/:id", labelKey: "client.title", icon: "clients",
      rule: has("contracts.client.read") },
  ],
};

export function menuFor(app: AppId, perms: ReadonlySet<string>): MenuItem[] {
  return MENUS[app].filter((item) => item.rule(perms));
}

/** Two initials from a display name ("Mona Example" -> "ME"); "?" when there is none. */
export function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  const first = [...(parts[0] ?? "")][0] ?? "";
  const last = parts.length > 1 ? ([...(parts[parts.length - 1] ?? "")][0] ?? "") : "";
  return (first + last).toUpperCase();
}

/** Where an app opens for this person: its first menu page they may open (the main button last), so a person
 * whose only key is, say, desk.release.manage lands on Settings, not on a page they may not see. */
export function appHome(app: AppId, perms: ReadonlySet<string>): string {
  const items = menuFor(app, perms);
  const first = items.find((i) => !i.primary) ?? items[0];
  return `/${app}/${first?.path ?? ""}`;
}
