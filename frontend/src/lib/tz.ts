import { format, parseISO, startOfMonth, addDays, addMonths, isSameDay } from "date-fns";
import { formatInTimeZone, toZonedTime } from "date-fns-tz";

export const SG_TZ = "Asia/Singapore";

export function nowSGT(): Date {
  return toZonedTime(new Date(), SG_TZ);
}

export function todaySGT(): Date {
  const n = nowSGT();
  return new Date(n.getFullYear(), n.getMonth(), n.getDate());
}

export function fmtSGT(date: Date | string, pattern = "yyyy-MM-dd"): string {
  const d = typeof date === "string" ? parseISO(date) : date;
  return formatInTimeZone(d, SG_TZ, pattern);
}

export function gridDays(monthAnchor: Date): Date[] {
  // Mon-start grid: 6 rows × 7 cols = 42 cells.
  const monthStart = startOfMonth(monthAnchor);
  const dayOfWeek = (monthStart.getDay() + 6) % 7; // Mon=0..Sun=6
  const gridStart = addDays(monthStart, -dayOfWeek);
  return Array.from({ length: 42 }, (_, i) => addDays(gridStart, i));
}

export { addMonths, isSameDay, format };
