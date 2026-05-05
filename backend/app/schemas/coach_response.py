"""Canonical CoachResponse Pydantic model.

This is the single source of truth for the structured payload the Claude Code
subprocess writes to ``$RESULT_PATH/result.json``. The same model is also the
DB-side hydration target and the API's plan response.

JSON-schema for the prompt is generated from this file via
``python -m app.schemas.export``.
"""

from __future__ import annotations

from datetime import date as Date
from datetime import datetime
from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.0.0"


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class FeasibilityVerdict(str, Enum):
    realistic = "realistic"
    unrealistic_too_ambitious = "unrealistic_too_ambitious"
    under_ambitious = "under_ambitious"


class ZoneMethodHR(str, Enum):
    lthr_friel_7 = "lthr_friel_7"
    karvonen_hrr_5 = "karvonen_hrr_5"
    hrmax_5 = "hrmax_5"


class ZoneMethodPace(str, Enum):
    vdot = "vdot"
    critical_speed = "critical_speed"
    blended = "blended"


class Phase(str, Enum):
    base = "base"
    build = "build"
    peak = "peak"
    taper = "taper"


class WorkoutType(str, Enum):
    easy = "easy"
    long = "long"
    threshold = "threshold"
    tempo = "tempo"
    vo2max = "vo2max"
    intervals = "intervals"
    fartlek = "fartlek"
    hills = "hills"
    strides = "strides"
    race_pace = "race_pace"
    recovery = "recovery"
    race = "race"
    rest = "rest"


class SegmentKind(str, Enum):
    warmup = "warmup"
    main = "main"
    recovery = "recovery"
    cooldown = "cooldown"
    strides = "strides"


# ---------------------------------------------------------------------------
# Building blocks
# ---------------------------------------------------------------------------


class TargetSpec(BaseModel):
    distance_m: float | None = None
    time_s: float | None = None


class FeasibilityAssessment(BaseModel):
    verdict: FeasibilityVerdict
    target: TargetSpec
    alternative_target: TargetSpec | None = None
    projected_gain_pct: Annotated[float, Field(ge=-50, le=50)]
    math_md: str = Field(..., description="Show your math: VDOT delta, weekly volume, etc.")


class HRZoneBound(BaseModel):
    zone: int = Field(..., ge=1, le=7)
    lo_bpm: float
    hi_bpm: float
    label: str


class HRZoneSpec(BaseModel):
    method: ZoneMethodHR
    source_values: dict[str, float]  # any of: lthr, hrmax, rhr
    bounds: list[HRZoneBound]
    derivation_md: str


class PaceRange(BaseModel):
    lo_pace_s_per_km: float
    hi_pace_s_per_km: float


class PaceZoneBound(BaseModel):
    zone: str  # E, M, T, I, R, or numeric "1".."5"
    lo_pace_s_per_km: float
    hi_pace_s_per_km: float
    label: str


class PaceZoneSpec(BaseModel):
    method: ZoneMethodPace
    vdot: float | None = None
    cs_mps: float | None = None
    bounds: list[PaceZoneBound]
    derivation_md: str


class HRRange(BaseModel):
    lo_bpm: float
    hi_bpm: float


class StructuredSegment(BaseModel):
    kind: SegmentKind
    duration_s: float | None = None
    distance_m: float | None = None
    repeats: int | None = None
    target_pace_range: PaceRange | None = None
    target_hr_range: HRRange | None = None
    target_rpe: int | None = Field(None, ge=1, le=10)
    notes: str | None = None


class EnvAdjustment(BaseModel):
    dewpoint_c_assumed: float | None = None
    pace_penalty_pct: float = 0.0
    hr_cap_bpm: float | None = None


class ReadinessFallback(BaseModel):
    kind: Literal["scale_down", "swap_easy", "rest"]
    notes: str | None = None


class Session(BaseModel):
    date_local: Date
    day_of_week: Literal["MO", "TU", "WE", "TH", "FR", "SA", "SU"]
    type: WorkoutType
    structured_segments: list[StructuredSegment]
    total_distance_km: float | None = None
    total_duration_s_est: float | None = None
    intensity_minutes_z3plus: float | None = None
    env_adjustment: EnvAdjustment = Field(default_factory=EnvAdjustment)
    fallback_if_low_readiness: ReadinessFallback | None = None
    notes_md: str = ""


class WeeklyBlock(BaseModel):
    week_index: int = Field(..., ge=0)
    phase: Phase
    target_volume_km: float
    target_quality_sessions: int
    theme_md: str = ""


class DataUsedWindow(BaseModel):
    start: Date
    end: Date
    count: int


class DataUsed(BaseModel):
    activities_window: DataUsedWindow | None = None
    daily_window: DataUsedWindow | None = None
    vo2max_latest: float | None = None
    lthr_source: str | None = None
    weather_source: str | None = None


class InvariantSelfCheck(BaseModel):
    id: str  # e.g. "I01_build_week_progression"
    passed: bool
    note: str = ""


class NextReview(BaseModel):
    iso: datetime
    trigger_hint: str = ""


# ---------------------------------------------------------------------------
# Top-level
# ---------------------------------------------------------------------------


class CoachResponse(BaseModel):
    """Structured payload returned by every coach invocation."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0.0"] = "1.0.0"
    feasibility_assessment: FeasibilityAssessment
    hr_zones: HRZoneSpec
    pace_zones: PaceZoneSpec
    weekly_blocks: list[WeeklyBlock]
    sessions: list[Session]
    data_used: DataUsed
    invariants_self_check: list[InvariantSelfCheck]
    rationale_md: str
    coach_notes_md: str
    next_review_at: NextReview
    confidence: Annotated[float, Field(ge=0.0, le=1.0)]
