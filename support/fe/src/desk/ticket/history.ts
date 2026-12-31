// The lines a ticket's history says, oldest first.
import { t, type TextKey } from "@/i18n";

import { span } from "../deadline";
import type { TicketPage } from "./ticket";

export interface Line {
  id: string;
  at: string;
  text: string;
  note: string | null;
}

const WORDS: Record<string, string> = { priority: "ticket.priorities", work_kind: "ticket.kinds" };

export function historyLines(ticket: TicketPage): Line[] {
  return ticket.around.history.map((line) => {
    const name = line.by ?? t("ticketLife.someone");
    const word = (value: string | null | undefined) => {
      if (!value) return t("cover.toConfirm");
      const group = WORDS[line.kind];
      return group ? t(`${group}.${value}` as TextKey) : value;
    };
    const values = { name, from: word(line.before), to: word(line.after) };
    let key = `ticketLife.history.${line.kind}`;
    let reason = "";
    if (line.kind === "waiting") reason = t(`ticketLife.waits.${line.reason}` as TextKey);
    if (line.kind === "closed") {
      reason = t(`ticketLife.reasons.${line.reason}` as TextKey);
      if (!line.by) key = "ticketLife.history.closedItself";
    }
    if (line.kind === "targets") { // "first reply/solution", in minutes
      const times = (value: string) => {
        const [first, solution] = value.split("/").map((minutes) => span(Number(minutes)));
        return t("deadline.times", { first: first!, solution: solution! });
      };
      values.from = times(line.before!);
      values.to = times(line.after!);
    }
    if (line.kind === "first_contact") {
      values.from = new Date(line.before!).toLocaleString("en-GB");
      values.to = new Date(line.after!).toLocaleString("en-GB");
    }
    return { id: line.id, at: line.at, note: line.note ?? null, text: t(key as TextKey, { ...values, reason }) };
  });
}
