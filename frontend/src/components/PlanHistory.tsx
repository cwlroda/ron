import { usePlanHistory } from "../lib/api";
import { fmtSGT } from "../lib/tz";

export function PlanHistory() {
  const { data, isLoading } = usePlanHistory();
  if (isLoading) return <div className="p-6 text-sm text-neutral-500">Loading…</div>;
  if (!data || data.length === 0)
    return <div className="p-6 text-sm text-neutral-500">No plan versions yet.</div>;

  return (
    <div className="divide-y divide-neutral-200">
      {data.map((entry) => (
        <div key={entry.plan_version_id} className="flex items-start gap-4 px-2 py-3">
          <div className="w-20 text-xs text-neutral-500">v{entry.version}</div>
          <div className="flex-1">
            <div className="text-sm font-medium">
              {entry.trigger_type ?? "—"}
              {entry.is_active && (
                <span className="ml-2 rounded bg-emerald-100 px-2 py-0.5 text-xs text-emerald-800">
                  active
                </span>
              )}
              {!entry.validation_passed && (
                <span className="ml-2 rounded bg-rose-100 px-2 py-0.5 text-xs text-rose-800">
                  validation failed
                </span>
              )}
            </div>
            <div className="text-xs text-neutral-500">
              {fmtSGT(entry.generated_at, "yyyy-MM-dd HH:mm 'SGT'")}
            </div>
            <div className="mt-1 line-clamp-3 text-sm text-neutral-700">{entry.rationale_md}</div>
          </div>
        </div>
      ))}
    </div>
  );
}
