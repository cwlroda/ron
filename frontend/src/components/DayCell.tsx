import { isSameDay } from "../lib/tz";
import type { SessionRow } from "../lib/api";

const TYPE_COLORS: Record<string, string> = {
  easy: "bg-workout-easy",
  long: "bg-workout-long",
  threshold: "bg-workout-threshold",
  tempo: "bg-workout-threshold",
  vo2max: "bg-workout-vo2max",
  intervals: "bg-workout-vo2max",
  recovery: "bg-workout-recovery",
  strides: "bg-workout-strides",
  race_pace: "bg-workout-race",
  race: "bg-workout-race",
  fartlek: "bg-workout-threshold",
  hills: "bg-workout-threshold",
  rest: "bg-workout-rest",
};

const STATUS_OPACITY: Record<string, string> = {
  scheduled: "opacity-100",
  completed: "opacity-100 ring-1 ring-emerald-500/40",
  skipped: "opacity-60 line-through",
  rescheduled: "opacity-70 italic",
  paused: "opacity-50",
};

function paceFmt(s_per_km: number): string {
  const mm = Math.floor(s_per_km / 60);
  const ss = Math.round(s_per_km - mm * 60);
  return `${mm}:${ss.toString().padStart(2, "0")}`;
}

function summary(session: SessionRow): string {
  if (session.workout_type === "rest") return "Rest";
  const dist = session.total_distance_km
    ? `${session.total_distance_km.toFixed(session.total_distance_km < 10 ? 1 : 0)} km`
    : "";
  // Try to extract a pace target from structure_json
  const segs = (session.structure_json as { structured_segments?: Array<Record<string, unknown>> })
    ?.structured_segments;
  let paceHint = "";
  if (Array.isArray(segs)) {
    const main = segs.find((x) => (x as { kind?: string }).kind === "main");
    const range = (main as { target_pace_range?: { lo_pace_s_per_km?: number } } | undefined)
      ?.target_pace_range;
    if (range?.lo_pace_s_per_km) {
      paceHint = `@ ${paceFmt(range.lo_pace_s_per_km)}`;
    }
  }
  const label =
    session.workout_type.charAt(0).toUpperCase() + session.workout_type.slice(1).replace(/_/g, " ");
  const parts = [dist, label, paceHint].filter(Boolean);
  return parts.join(" · ");
}

interface Props {
  date: Date;
  isCurrentMonth: boolean;
  isToday: boolean;
  session: SessionRow | undefined;
  onClick: (s: SessionRow | undefined, d: Date) => void;
}

export function DayCell({ date, isCurrentMonth, isToday, session, onClick }: Props) {
  const wt = session?.workout_type ?? "";
  const colorClass = TYPE_COLORS[wt] || "bg-transparent";
  const statusClass = session ? STATUS_OPACITY[session.status] || "" : "";

  return (
    <button
      onClick={() => onClick(session, date)}
      className={[
        "h-24 border border-neutral-200 p-2 text-left transition-colors hover:bg-neutral-100",
        isCurrentMonth ? "bg-white" : "bg-neutral-50 text-neutral-400",
        isToday ? "ring-2 ring-neutral-900" : "",
      ].join(" ")}
    >
      <div className="mb-1 flex items-center justify-between text-xs">
        <span className={isToday ? "font-semibold text-neutral-900" : "text-neutral-500"}>
          {date.getDate()}
        </span>
        {session && wt !== "rest" && (
          <span className={`h-2 w-2 rounded-full ${colorClass}`} />
        )}
      </div>
      {session && (
        <div className={`text-[11px] leading-tight text-neutral-700 ${statusClass}`}>
          {summary(session)}
        </div>
      )}
    </button>
  );
}

// silence unused
isSameDay;
