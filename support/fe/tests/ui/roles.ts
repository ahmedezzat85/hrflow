// The suggested roles of SIGN-1a/1c, with made-up people. Kept equal to the table in
// docs/platform/m2-story-plans.md (SIGN-1a).
export const ROLES = {
  agent: [
    "contracts.client.read", "contracts.client.write", "contracts.agreement.read", "contracts.agreement.write",
    "contracts.billing.request", "desk.ticket.read", "desk.ticket.write", "desk.charge.price", "desk.connection.read",
  ],
  manager: [
    "contracts.client.read", "contracts.client.write", "contracts.agreement.read", "contracts.agreement.write",
    "contracts.billing.request", "contracts.cover.release", "contracts.trusted_client.manage", "contracts.unpaid.read",
    "contracts.sla.manage", "desk.ticket.read", "desk.ticket.write", "desk.charge.price", "desk.release.manage",
    "desk.connection.read", "desk.charge.waive", "desk.file.purge",
  ],
  officer: [
    "contracts.client.read", "contracts.client.write", "contracts.agreement.read", "contracts.agreement.write",
    "contracts.billing.request", "desk.ticket.read",
  ],
  viewer: ["contracts.client.read", "contracts.agreement.read", "desk.ticket.read"],
} as const;

export type RoleName = keyof typeof ROLES;

export const HRFLOW = "https://hrflow.demo.localhost";

export interface SessionReply {
  name: string;
  permissions: string[];
  hrflow_areas: string[];
  hrflow_url: string | null;
}

export function sessionFor(role: RoleName, extra: Partial<SessionReply> = {}): SessionReply {
  return { name: "Mona Example", permissions: [...ROLES[role]], hrflow_areas: [], hrflow_url: HRFLOW, ...extra };
}
