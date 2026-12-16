export interface Run {
  id: number;
  name: string;
  agent: string;
  started_at: number;
  ended_at: number | null;
  status: string;
  total_cost: number;
  tokens_in: number;
  tokens_out: number;
  metadata: Record<string, unknown>;
  replay_of: number | null;
}

export interface RunSummary extends Run {
  flags: string[];
}

export interface Step {
  id: number;
  run_id: number;
  idx: number;
  type: "llm" | "tool";
  name: string;
  started_at: number;
  duration_ms: number;
  input: unknown;
  output: unknown;
  error: string | null;
  model: string | null;
  tokens_in: number;
  tokens_out: number;
  cost: number;
}

export interface Flag {
  id: number;
  run_id: number;
  detector: string;
  severity: "low" | "medium" | "high";
  message: string;
  step_ids: number[];
}

export interface RunDetail {
  run: Run;
  steps: Step[];
  flags: Flag[];
}

export interface StepChange {
  kind: "same" | "changed" | "added" | "removed";
  a: string | null;
  b: string | null;
}

export interface RunDiff {
  a_id: number;
  b_id: number;
  steps: StepChange[];
  flags_fixed: string[];
  flags_new: string[];
  flags_kept: string[];
  cost_delta: number;
  tokens_in_delta: number;
  tokens_out_delta: number;
  status: [string, string];
  counts: Record<string, number>;
}

export interface Comparison {
  a: RunDetail;
  b: RunDetail;
  diff: RunDiff;
}
