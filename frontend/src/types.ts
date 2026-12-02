export type Status =
  | "queued"
  | "running"
  | "passed"
  | "failed"
  | "error"
  | "cancelled"
  | "interrupted";
export interface Scenario {
  id: string;
  title: string;
  subtitle: string;
  language: string;
  filename: string;
  severity: string;
  tags: string[];
  code: string;
  tests: string;
  logs: string;
}
export interface Run {
  id: string;
  created_at: string;
  updated_at: string;
  title: string;
  scenario_id: string | null;
  mode: string;
  language: string;
  status: Status;
  attempts: number;
  duration_ms: number;
  tokens: number;
  original_code?: string;
  patched_code?: string;
  tests?: string;
  diff?: string;
  error: string | null;
  result?: Record<string, unknown>;
}
export interface StreamEvent {
  run_id: string;
  seq: number;
  type: string;
  timestamp: string;
  data: Record<string, unknown>;
}
export interface Metrics {
  total_runs: number;
  completed_runs: number;
  passed_runs: number;
  pass_rate: number;
  mean_repair_loops: number;
  p95_latency_ms: number;
  total_tokens: number;
}
export interface NodeState {
  state: string;
  duration_ms: number;
  attempt: number;
  output: unknown;
}
export const terminalStatuses = new Set([
  "passed",
  "failed",
  "error",
  "cancelled",
  "interrupted",
]);
