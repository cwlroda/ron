import { useQuery } from "@tanstack/react-query";

type Zones = {
  measured_at: string | null;
  vo2max_running: number | null;
  lthr_bpm: number | null;
  lt_pace_s_per_km: number | null;
  max_hr: number | null;
  fitness_age: number | null;
};

type SettingsRead = {
  coach_mode: string;
  auto_pause_distance_tolerance_pct: number;
  auto_pause_duration_tolerance_min: number;
  auto_pause_consecutive_misses: number;
  open_meteo_lat: number;
  open_meteo_lon: number;
};

export function Settings() {
  const settings = useQuery({
    queryKey: ["settings"],
    queryFn: () => fetch("/api/settings").then((r) => r.json() as Promise<SettingsRead>),
  });
  const zones = useQuery({
    queryKey: ["settings", "zones"],
    queryFn: () => fetch("/api/settings/zones").then((r) => r.json() as Promise<Zones | null>),
  });

  return (
    <div className="space-y-6 p-6">
      <section>
        <h2 className="mb-2 text-sm uppercase tracking-wide text-neutral-500">Runtime</h2>
        <dl className="grid grid-cols-2 gap-2 text-sm">
          <Row label="Coach mode" value={settings.data?.coach_mode ?? "—"} />
          <Row
            label="Auto-pause: distance tol."
            value={`${settings.data?.auto_pause_distance_tolerance_pct ?? "?"}%`}
          />
          <Row
            label="Auto-pause: duration tol."
            value={`${settings.data?.auto_pause_duration_tolerance_min ?? "?"} min`}
          />
          <Row
            label="Auto-pause: consecutive misses"
            value={String(settings.data?.auto_pause_consecutive_misses ?? "?")}
          />
          <Row
            label="Location"
            value={
              settings.data
                ? `${settings.data.open_meteo_lat.toFixed(4)}, ${settings.data.open_meteo_lon.toFixed(4)}`
                : "—"
            }
          />
        </dl>
        <p className="mt-3 text-xs text-neutral-500">
          Edit these via <code className="rounded bg-neutral-100 px-1 py-0.5">.env</code> and restart the
          backend.
        </p>
      </section>

      <section>
        <h2 className="mb-2 text-sm uppercase tracking-wide text-neutral-500">Latest zones</h2>
        {zones.data ? (
          <dl className="grid grid-cols-2 gap-2 text-sm">
            <Row
              label="VO₂max"
              value={zones.data.vo2max_running ? `${zones.data.vo2max_running.toFixed(1)} ml/kg/min` : "—"}
            />
            <Row label="LTHR" value={zones.data.lthr_bpm ? `${zones.data.lthr_bpm} bpm` : "—"} />
            <Row
              label="LT pace"
              value={zones.data.lt_pace_s_per_km ? formatPace(zones.data.lt_pace_s_per_km) : "—"}
            />
            <Row label="Max HR" value={zones.data.max_hr ? `${zones.data.max_hr} bpm` : "—"} />
            <Row
              label="Fitness age"
              value={zones.data.fitness_age ? `${zones.data.fitness_age}` : "—"}
            />
            <Row
              label="Measured"
              value={zones.data.measured_at ?? "—"}
            />
          </dl>
        ) : (
          <p className="text-sm text-neutral-500">No metrics synced yet. Click "Sync Garmin".</p>
        )}
      </section>
    </div>
  );
}

function formatPace(s: number): string {
  const mm = Math.floor(s / 60);
  const ss = Math.round(s - mm * 60);
  return `${mm}:${ss.toString().padStart(2, "0")}/km`;
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <>
      <dt className="text-neutral-500">{label}</dt>
      <dd className="font-medium">{value}</dd>
    </>
  );
}
