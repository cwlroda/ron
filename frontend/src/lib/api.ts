import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

const API = "/api";

async function fetchJSON<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`${res.status} ${res.statusText}: ${text}`);
  }
  if (res.status === 204) return undefined as unknown as T;
  return res.json() as Promise<T>;
}

export type Goal = {
  id: number;
  type: "time" | "distance" | "combined";
  target_distance_m: number | null;
  target_time_s: number | null;
  race_date: string | null;
  frequency_per_week: number;
  training_days_iso: string;
  weeks_total: number;
  status: string;
  created_at: string;
};

export type SessionRow = {
  id: number;
  plan_version_id: number;
  date: string;
  status: string;
  workout_type: string;
  structure_json: Record<string, unknown>;
  targets_json: Record<string, unknown>;
  total_distance_km: number | null;
  total_duration_s_est: number | null;
  notes_md: string;
  completed_activity_id: number | null;
};

export type PlanVersion = {
  id: number;
  goal_id: number;
  version: number;
  generated_at: string;
  rationale_md: string;
  feasibility_assessment_md: string;
  hr_zones_json: Record<string, unknown>;
  pace_zones_json: Record<string, unknown>;
  full_plan_json: Record<string, unknown>;
  is_active: boolean;
  validation_passed: boolean;
};

export type CostSummary = {
  today_usd: number;
  last_7d_usd: number;
  last_30d_usd: number;
  runs_today: number;
};

export type PlanHistoryEntry = {
  plan_version_id: number;
  version: number;
  generated_at: string;
  trigger_event_id: number | null;
  trigger_type: string | null;
  rationale_md: string;
  is_active: boolean;
  validation_passed: boolean;
};

export function useActiveGoal() {
  return useQuery({
    queryKey: ["goal", "active"],
    queryFn: () => fetchJSON<Goal | null>(`${API}/goals/active`),
  });
}

export function useActivePlan() {
  return useQuery({
    queryKey: ["plan", "active"],
    queryFn: () => fetchJSON<PlanVersion | null>(`${API}/plan/active`),
  });
}

export function useSessions(start?: string, end?: string) {
  const params = new URLSearchParams();
  if (start) params.set("start", start);
  if (end) params.set("end", end);
  const qs = params.toString();
  return useQuery({
    queryKey: ["sessions", start ?? "", end ?? ""],
    queryFn: () => fetchJSON<SessionRow[]>(`${API}/sessions${qs ? `?${qs}` : ""}`),
  });
}

export function useCostSummary() {
  return useQuery({
    queryKey: ["cost", "summary"],
    queryFn: () => fetchJSON<CostSummary>(`${API}/settings/cost`),
  });
}

export function usePlanHistory() {
  return useQuery({
    queryKey: ["history", "plans"],
    queryFn: () => fetchJSON<PlanHistoryEntry[]>(`${API}/history/plans`),
  });
}

export function useTriggerMutation(path: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body?: object) =>
      fetchJSON<{ plan_event_id: number; validation_passed: boolean }>(`${API}${path}`, {
        method: "POST",
        body: body ? JSON.stringify(body) : undefined,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["plan", "active"] });
      qc.invalidateQueries({ queryKey: ["sessions"] });
      qc.invalidateQueries({ queryKey: ["goal", "active"] });
      qc.invalidateQueries({ queryKey: ["cost", "summary"] });
      qc.invalidateQueries({ queryKey: ["history", "plans"] });
    },
  });
}
