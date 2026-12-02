export type Label = "significant" | "noise";
export type Status = "prefiltered" | "pending_judge" | "judged" | "judge_failed";

export interface LastCheck {
  fetched_at: number;
  outcome: string;
  detail: string;
}

export interface Source {
  id: number;
  kind: "feed" | "page";
  url: string;
  goal: string;
  interval_s: number;
  enabled: boolean;
  owned_ack: boolean;
  demo: boolean;
  last_run_at: number | null;
  last_check: LastCheck | null;
  change_count: number;
}

export interface SeriesPoint {
  id: number;
  t: number;
  magnitude: number;
  label: Label | null;
  confidence: number | null;
  score: number;
  status: Status;
}

export interface ChangeSummary {
  id: number;
  source_id: number;
  entry_key: string;
  status: Status;
  label: Label | null;
  confidence: number | null;
  reason: string | null;
  user_label: Label | null;
  norm_ratio: number;
  created_at: number;
  prefilter_reason: string | null;
  model: string | null;
  prompt_version: string | null;
  alerted: boolean;
  diff_preview: string;
}

export interface Verdict {
  id: number;
  kind: string;
  label: Label | null;
  reason: string | null;
  confidence: number | null;
  model: string | null;
  prompt_version: string | null;
  raw_output: string | null;
  judged_at: number;
}

export interface AlertRow {
  id: number;
  change_id: number;
  rule_id: number;
  reason: string;
  created_at: number;
  webhook_status: string | null;
}

export interface ChangeDetail extends Omit<ChangeSummary, "diff_preview"> {
  before: string;
  after: string;
  diff: string;
  raw_output: string | null;
  verdicts: Verdict[];
  alerts: AlertRow[];
  source: { goal: string; url: string; kind: string; demo: boolean };
}

export interface Rule {
  id: number;
  name: string;
  source_id: number | null;
  label: Label | "any";
  min_confidence: number;
  include: string[];
  exclude: string[];
  numeric_pct: number | null;
  hybrid: boolean;
  webhook_url: string | null;
  enabled: boolean;
}

export type RuleInput = Omit<Rule, "id">;

export interface Health {
  db: boolean;
  ollama: { reachable: boolean; model: string; model_present: boolean; host: string };
  queued: number;
}

export interface Confusion {
  tp: number;
  fp: number;
  fn: number;
  tn: number;
}

export interface MethodSummary {
  precision: number;
  recall: number;
  f1: number;
  false_alert_rate: number;
  ci: { precision: number[]; recall: number[]; false_alert_rate: number[] };
}

export interface EvalResult {
  model: string;
  prompt_version: string;
  ollama_version: string;
  n: number;
  runs: number;
  agreement: number;
  judge_failures: number;
  generated_at: string;
  file: string;
  judge: MethodSummary;
  baselines: Record<string, MethodSummary & { threshold?: number }>;
  per_category: Record<string, Confusion>;
}
