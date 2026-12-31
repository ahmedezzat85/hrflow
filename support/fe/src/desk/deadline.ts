// How a length of time and a deadline are written (SLA-1). Times are shown in the browser's own zone.
import { t } from "@/i18n";

/** "40 min", "4 h", "1 h 25 min". */
export function span(minutes: number): string {
  const hours = String(Math.floor(minutes / 60));
  const rest = String(minutes % 60);
  if (minutes < 60) return t("deadline.minutes", { minutes: rest });
  return minutes % 60 ? t("deadline.hoursMinutes", { hours, minutes: rest }) : t("deadline.hours", { hours });
}

const clock = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit" });
const weekday = new Intl.DateTimeFormat("en-GB", { weekday: "short" });
const date = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" });

/** "Today 15:00", "Sun 11:00" within a week, else "12 Jan 11:00". */
export function moment(iso: string, now: number = Date.now()): string {
  const at = new Date(iso);
  const today = new Date(now);
  const days = Math.round((new Date(at).setHours(0, 0, 0, 0) - new Date(today).setHours(0, 0, 0, 0)) / 86_400_000);
  const day = days === 0 ? t("deadline.today") : Math.abs(days) < 7 ? weekday.format(at) : date.format(at);
  return `${day} ${clock.format(at)}`;
}
