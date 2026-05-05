import { useActiveGoal, useActivePlan, useCostSummary, useTriggerMutation } from "../lib/api";
import { fmtSGT, todaySGT } from "../lib/tz";
import { differenceInWeeks, parseISO } from "date-fns";

function paceFmt(seconds: number): string {
  const mm = Math.floor(seconds / 60);
  const ss = Math.round(seconds - mm * 60);
  return `${mm}:${ss.toString().padStart(2, "0")}`;
}

function goalLine(goal: NonNullable<ReturnType<typeof useActiveGoal>["data"]>): string {
  if (goal.target_distance_m && goal.target_time_s) {
    const km = goal.target_distance_m / 1000;
    const pace = goal.target_time_s / km;
    return `${km.toFixed(1)} km in ${Math.floor(goal.target_time_s / 60)}:${(goal.target_time_s % 60)
      .toString()
      .padStart(2, "0")} (${paceFmt(pace)}/km)`;
  }
  if (goal.target_distance_m) return `${(goal.target_distance_m / 1000).toFixed(1)} km`;
  if (goal.target_time_s) return `${Math.floor(goal.target_time_s / 60)}:${(goal.target_time_s % 60).toString().padStart(2, "0")}`;
  return "—";
}

export function TopBar() {
  const { data: goal } = useActiveGoal();
  const { data: plan } = useActivePlan();
  const { data: cost } = useCostSummary();
  const sync = useTriggerMutation("/sync");
  const morning = useTriggerMutation("/triggers/morning_check");
  const pause = useTriggerMutation("/pause");
  const resume = useTriggerMutation("/resume");

  const today = todaySGT();
  const weeksRemaining = goal?.race_date
    ? Math.max(0, differenceInWeeks(parseISO(goal.race_date), today))
    : null;

  return (
    <header className="border-b border-neutral-200 bg-white">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-4 px-6 py-4">
        <div className="flex-1 min-w-[260px]">
          <div className="text-xs uppercase tracking-wide text-neutral-500">Goal</div>
          <div className="font-medium">
            {goal ? goalLine(goal) : "No active goal"}
            {goal?.status === "paused" && (
              <span className="ml-2 rounded bg-amber-100 px-2 py-0.5 text-xs text-amber-800">
                paused
              </span>
            )}
          </div>
          <div className="text-xs text-neutral-500">
            {goal?.race_date && `Race ${fmtSGT(goal.race_date, "MMM d, yyyy")}`}
            {weeksRemaining !== null && ` · ${weeksRemaining} weeks remaining`}
          </div>
        </div>

        <div className="hidden md:block">
          <div className="text-xs uppercase tracking-wide text-neutral-500">Plan version</div>
          <div className="font-medium">v{plan?.version ?? "—"}</div>
        </div>

        <div className="hidden md:block">
          <div className="text-xs uppercase tracking-wide text-neutral-500">Coach usage</div>
          <div className="font-medium">
            ${cost?.today_usd?.toFixed(3) ?? "0.000"} today · ${cost?.last_30d_usd?.toFixed(2) ?? "0.00"} 30d
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Btn
            disabled={sync.isPending}
            onClick={() => sync.mutate(undefined)}
            label={sync.isPending ? "Syncing…" : "Sync Garmin"}
          />
          <Btn
            disabled={morning.isPending || !goal || goal.status !== "active"}
            onClick={() => morning.mutate(undefined)}
            label={morning.isPending ? "Running…" : "Run morning check"}
          />
          {goal?.status === "active" ? (
            <Btn
              disabled={pause.isPending}
              onClick={() => pause.mutate({})}
              label={pause.isPending ? "Pausing…" : "Pause"}
            />
          ) : goal?.status === "paused" ? (
            <Btn
              disabled={resume.isPending}
              onClick={() => resume.mutate({})}
              label={resume.isPending ? "Resuming…" : "Resume"}
            />
          ) : null}
        </div>
      </div>
    </header>
  );
}

function Btn({
  label,
  onClick,
  disabled,
}: {
  label: string;
  onClick: () => void;
  disabled?: boolean;
}) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className="rounded border border-neutral-300 bg-white px-3 py-1.5 text-sm font-medium text-neutral-800 shadow-sm hover:bg-neutral-50 disabled:opacity-50"
    >
      {label}
    </button>
  );
}
