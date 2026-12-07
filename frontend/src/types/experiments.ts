import type { Platform } from "./results";

export type ExperimentAttribute = "hook_type" | "video_format" | "cover" | "music" | "search_keyword";

export interface Template {
  attribute: ExperimentAttribute;
  title: string;
  hypothesis: string;
  /** the allowed variant names; empty when the person names them */
  labels: { value: string; name: string }[];
  outputs: string;
  min_variants: number;
  max_variants: number;
}

export interface Checkpoint {
  mark: string;
  due_at: string;
  done: boolean;
  overdue: boolean;
}

export interface ExperimentPost {
  post_id: string;
  source_label: string;
  source_id: string;
  variant_id: string | null;
  post_url: string;
  posted_at: string;
  age_days: number;
  ratio: number | null;
  checkpoints: Checkpoint[];
}

export interface Variant {
  variant_id: string;
  label: string;
  /** hook_N, silent, a cover name; empty while still to make */
  output: string;
  planned_on: string | null;
  posts: ExperimentPost[];
}

export interface Verdict {
  status: "too_few_data" | "no_clear_winner" | "winner";
  winner: string | null;
  message: string;
  /** the baseline behind the ratios is built from fewer than 5 posts */
  thin_baseline: boolean;
  variants: { label: string; posts: number; measured: number; median_ratio: number | null }[];
}

export interface Experiment {
  experiment_id: string;
  product_id: string;
  attribute: ExperimentAttribute;
  hypothesis: string;
  platform: Platform;
  starts_on: string | null;
  variants: Variant[];
  verdict: Verdict;
}

export interface ExperimentList {
  experiments: Experiment[];
  templates: Template[];
  rules: { min_measured: number; win_margin: number; spacing_days: number; checkpoints: string[] };
}

export interface NewExperiment {
  product_id: string;
  attribute: ExperimentAttribute;
  hypothesis: string;
  platform: Platform;
  starts_on?: string;
  variants: { label: string; output: string }[];
}
