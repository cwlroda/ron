import type { SessionRow } from "../lib/api";
import { fmtSGT } from "../lib/tz";

interface Segment {
  kind: string;
  duration_s?: number | null;
  distance_m?: number | null;
  repeats?: number | null;
  target_pace_range?: { lo_pace_s_per_km: number; hi_pace_s_per_km: number };
  target_hr_range?: { lo_bpm: number; hi_bpm: number };
  target_rpe?: number | null;
  notes?: string | null;
}

function paceFmt(s: number): string {
  const mm = Math.floor(s / 60);
  const ss = Math.round(s - mm * 60);
  return `${mm}:${ss.toString().padStart(2, "0")}/km`;
}

interface Props {
  date: Date;
  session: SessionRow | undefined;
  onClose: () => void;
}

export function DayDetailModal({ date, session, onClose }: Props) {
  const segments = (session?.structure_json as { structured_segments?: Segment[] } | undefined)
    ?.structured_segments || [];
  const env = (session?.targets_json as { env_adjustment?: { dewpoint_c_assumed?: number; pace_penalty_pct?: number; hr_cap_bpm?: number | null } } | undefined)
    ?.env_adjustment;
  const fallback = (session?.structure_json as { fallback_if_low_readiness?: { kind: string; notes?: string } } | undefined)
    ?.fallback_if_low_readiness;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-neutral-900/40 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="w-full max-w-xl rounded-lg bg-white p-6 shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-4 flex items-center justify-between">
          <div>
            <div className="text-xs uppercase tracking-wide text-neutral-500">
              {fmtSGT(date, "EEEE")}
            </div>
            <div className="text-lg font-medium">{fmtSGT(date, "MMMM d, yyyy")}</div>
          </div>
          <button
            onClick={onClose}
            className="rounded p-1 text-neutral-500 hover:bg-neutral-100"
            aria-label="Close"
          >
            ✕
          </button>
        </div>

        {!session && (
          <div className="text-sm text-neutral-500">No scheduled session for this day.</div>
        )}

        {session && (
          <div className="space-y-4">
            <div>
              <span className="rounded bg-neutral-100 px-2 py-0.5 text-xs font-medium uppercase tracking-wide text-neutral-700">
                {session.workout_type.replace(/_/g, " ")}
              </span>
              <span className="ml-2 text-xs text-neutral-500">{session.status}</span>
            </div>

            <div className="grid grid-cols-2 gap-3 text-sm">
              {session.total_distance_km && (
                <Stat label="Distance" value={`${session.total_distance_km.toFixed(1)} km`} />
              )}
              {session.total_duration_s_est && (
                <Stat
                  label="Duration"
                  value={`${Math.round(session.total_duration_s_est / 60)} min`}
                />
              )}
              {env?.dewpoint_c_assumed != null && (
                <Stat label="Dewpoint" value={`${env.dewpoint_c_assumed.toFixed(0)} °C`} />
              )}
              {env?.pace_penalty_pct ? (
                <Stat label="Heat penalty" value={`+${env.pace_penalty_pct.toFixed(0)}%`} />
              ) : null}
              {env?.hr_cap_bpm ? (
                <Stat label="HR cap" value={`${env.hr_cap_bpm} bpm`} />
              ) : null}
            </div>

            {segments.length > 0 && (
              <div>
                <div className="mb-2 text-xs uppercase tracking-wide text-neutral-500">
                  Structure
                </div>
                <ol className="space-y-1 text-sm">
                  {segments.map((s, i) => (
                    <li key={i} className="rounded border border-neutral-200 px-3 py-2">
                      <span className="font-medium capitalize">{s.kind}</span>
                      {s.distance_m && <span className="ml-2">{(s.distance_m / 1000).toFixed(2)} km</span>}
                      {s.duration_s && <span className="ml-2">{Math.round(s.duration_s / 60)} min</span>}
                      {s.repeats && s.repeats > 1 && <span className="ml-2">× {s.repeats}</span>}
                      {s.target_pace_range && (
                        <div className="text-xs text-neutral-600">
                          pace {paceFmt(s.target_pace_range.lo_pace_s_per_km)}–
                          {paceFmt(s.target_pace_range.hi_pace_s_per_km)}
                        </div>
                      )}
                      {s.target_hr_range && (
                        <div className="text-xs text-neutral-600">
                          HR {s.target_hr_range.lo_bpm}–{s.target_hr_range.hi_bpm} bpm
                        </div>
                      )}
                      {s.target_rpe != null && (
                        <div className="text-xs text-neutral-600">RPE {s.target_rpe}/10</div>
                      )}
                      {s.notes && <div className="mt-1 text-xs text-neutral-500">{s.notes}</div>}
                    </li>
                  ))}
                </ol>
              </div>
            )}

            {fallback && (
              <div className="rounded border-l-2 border-amber-400 bg-amber-50 px-3 py-2 text-sm">
                <div className="text-xs uppercase tracking-wide text-amber-700">
                  Fallback if readiness is low
                </div>
                <div className="text-amber-900">{fallback.kind.replace(/_/g, " ")}</div>
                {fallback.notes && <div className="text-xs text-amber-800">{fallback.notes}</div>}
              </div>
            )}

            {session.notes_md && (
              <div className="text-sm text-neutral-700">{session.notes_md}</div>
            )}

            {session.completed_activity_id != null && (
              <div className="text-xs text-emerald-700">
                Completed (Garmin activity #{session.completed_activity_id})
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="text-xs uppercase tracking-wide text-neutral-500">{label}</div>
      <div className="font-medium">{value}</div>
    </div>
  );
}
