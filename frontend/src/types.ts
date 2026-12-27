export type Status = "healthy" | "warning" | "critical" | "failed" | "initializing";

export interface Readings {
  temperature: number;
  vibration: number;
  current: number;
  rpm: number;
  power_kw: number;
  load: number;
  ambient: number;
}

export interface TwinState {
  status: Status;
  health_pct: number | null;
  wear_est: number | null;
  rul_hours: number | null;
  anomaly_score: number | null;
  anomaly: boolean;
  diagnosis: string[];
  fault_suspected: boolean;
  recommendation: string;
  cooling_factor: number | null;
  warming_up: boolean;
}

export interface Point {
  ts: number;
  sim_hour: number;
  readings: Readings;
  twin: TwinState;
  truth?: { wear: number; faults: string[] } | null;
}

export interface Alert {
  id: number;
  motor_id: string;
  kind: string;
  severity: "warning" | "critical";
  message: string;
  ts: number;
  resolved_ts: number | null;
}

export interface Motor {
  motor_id: string;
  name: string;
  latest: Point | null;
  active_alerts: Alert[];
}

export interface SimRun {
  points: { hour: number; temperature: number; vibration: number; wear: number }[];
  time_to_failure_hours: number | null;
  survives_horizon: boolean;
  peak_temperature: number;
  energy_kwh: number;
  hours: number;
}

export interface WhatIfResult {
  motor_id: string;
  start: { wear_est: number; cooling_factor: number; load: number; ambient: number };
  baseline: SimRun;
  scenario: SimRun & { load: number; ambient: number; repair_first: boolean };
}

export interface ModelReport {
  trained_at: string;
  training_runs: number;
  samples: { train: number; test: number };
  rul_cap_hours: number;
  wear: { mae: number; r2: number };
  rul: { mae_hours: number; rmse_hours: number; r2: number; mae_hours_last_300h: number };
  anomaly: { false_alarm_rate: number; detection_rate_degraded: number; detection_rate_new_faults: number };
  feature_importance: { feature: string; importance: number }[];
  window_hours: number;
}
