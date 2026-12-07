import type { Platform, SourceKind } from "./results";

export type TodoKind = "sample" | "planned" | "measure" | "refresh" | "cadence" | "post" | "series" | "trend";

export interface TodoSource {
  source_kind: SourceKind;
  source_id: string;
  variant_id: string | null;
}

export interface Todo {
  id: string;
  kind: TodoKind;
  title: string;
  why: string;
  /** the page (or step) that does it */
  link: string;
  /** only on "post" items: what a plan for it would be about */
  source?: TodoSource;
  /** only on "post" items: the Ready-to-post checks of the output */
  preflight?: FixFirst;
}

export interface FixFirst {
  verdict: string;
  fail: number;
  warn: number;
  first_problem: string | null;
}

export interface Cadence {
  platform: Platform;
  /** only on the rows of an account */
  account_id?: string;
  account_label?: string;
  posted_7d: number;
  planned_7d: number;
  state: "low" | "on_track" | "full";
}

export interface Board {
  /** most urgent first */
  items: Todo[];
  cadence: Cadence[];
  rules: { weekly_min: number; weekly_max: number; close_days: number };
  /** today in Vietnam */
  summary: { posted: number; planned: number; missed: number };
  daily: { target: number; min: number; max: number; busy: { date: string; name: string; count: number }[] };
}

export interface PlanWarning {
  code: "same_output" | "cadence" | "silent_same_day" | "too_similar" | "similar_other_account";
  message: string;
}

export interface Plan extends TodoSource {
  plan_id: string;
  platform: Platform;
  account_id: string | null;
  account_label: string | null;
  /** ISO time */
  planned_at: string;
  status: "planned" | "done" | "skipped";
  post_id: string | null;
  name: string;
  platform_name: string;
  link: string;
  warnings: PlanWarning[];
}

export interface PlanChanges {
  platform?: Platform;
  /** an empty string removes the account */
  account_id?: string;
  planned_at?: string;
}

export interface NewPlan extends TodoSource {
  platform: Platform;
  account_id?: string;
  planned_at: string;
}

export interface WeekPost {
  post_id: string;
  name: string;
  kind: string;
  ratio: number;
  /** views a day after posting */
  views: number;
  posted_at: string;
  video_format: string | null;
  hook_type: string | null;
  hook_text: string | null;
  music: boolean | null;
}

export interface WeekGroup {
  key: string;
  platform: Platform;
  account_id: string | null;
  label: string;
  posted_7d: number;
  planned_7d: number;
  state: "low" | "on_track" | "high";
  days_since_last: number | null;
  /** posts of the week without numbers from 24 hours after posting */
  unmeasured: number;
  best: WeekPost | null;
  worst: WeekPost | null;
  baseline: { median_views: number; posts: number; few: boolean } | null;
}

export interface WeekCompared {
  value: string;
  posts: number;
  median_ratio: number;
  few: boolean;
}

export interface WeekAction {
  id: string;
  kind: string;
  title: string;
  why: string;
  link: string;
}

export interface WeekReview {
  since: string;
  until: string;
  target: { min: number; max: number };
  groups: WeekGroup[];
  formats: { video_format: WeekCompared | null; hook_type: WeekCompared | null };
  questions: { unanswered: number; top: { comment_id: string; text: string; likes: number | null; post_id: string; post_name: string }[] };
  samples: { sample_id: string; name: string; state: "due_soon" | "overdue"; post_by: string }[];
  to_measure: number;
  actions: WeekAction[];
  /** what is thin or missing in the data */
  notes: string[];
}
