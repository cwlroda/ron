import { useMemo, useState } from "react";
import { useSessions } from "../lib/api";
import type { SessionRow } from "../lib/api";
import { addMonths, fmtSGT, gridDays, todaySGT } from "../lib/tz";
import { DayCell } from "./DayCell";
import { DayDetailModal } from "./DayDetailModal";

const DOW_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export function MonthCalendar() {
  const [anchor, setAnchor] = useState(todaySGT());
  const days = useMemo(() => gridDays(anchor), [anchor]);
  const start = fmtSGT(days[0]);
  const end = fmtSGT(days[days.length - 1]);
  const { data: sessions } = useSessions(start, end);

  const byDate = useMemo(() => {
    const m = new Map<string, SessionRow>();
    (sessions || []).forEach((s) => m.set(s.date, s));
    return m;
  }, [sessions]);

  const today = todaySGT();
  const [open, setOpen] = useState<{ session: SessionRow | undefined; date: Date } | null>(null);

  return (
    <div>
      <div className="mb-4 flex items-center justify-between">
        <button
          onClick={() => setAnchor(addMonths(anchor, -1))}
          className="rounded px-3 py-1 text-sm text-neutral-600 hover:bg-neutral-100"
        >
          ← Prev
        </button>
        <h2 className="text-lg font-medium tracking-tight">{fmtSGT(anchor, "MMMM yyyy")}</h2>
        <button
          onClick={() => setAnchor(addMonths(anchor, 1))}
          className="rounded px-3 py-1 text-sm text-neutral-600 hover:bg-neutral-100"
        >
          Next →
        </button>
      </div>

      <div className="grid grid-cols-7 border-b border-neutral-200 text-xs uppercase tracking-wide text-neutral-500">
        {DOW_LABELS.map((d) => (
          <div key={d} className="px-2 pb-1 text-center">
            {d}
          </div>
        ))}
      </div>

      <div className="grid grid-cols-7">
        {days.map((d) => {
          const key = fmtSGT(d);
          const s = byDate.get(key);
          const isCurrentMonth = d.getMonth() === anchor.getMonth();
          const isToday = key === fmtSGT(today);
          return (
            <DayCell
              key={key}
              date={d}
              isCurrentMonth={isCurrentMonth}
              isToday={isToday}
              session={s}
              onClick={(sess, day) => setOpen({ session: sess, date: day })}
            />
          );
        })}
      </div>

      {open && (
        <DayDetailModal
          date={open.date}
          session={open.session}
          onClose={() => setOpen(null)}
        />
      )}
    </div>
  );
}
