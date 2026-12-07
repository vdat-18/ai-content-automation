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
}

export interface Cadence {
  platform: Platform;
  posted_7d: number;
  planned_7d: number;
  state: "low" | "on_track" | "full";
}

export interface Board {
  /** most urgent first */
  items: Todo[];
  cadence: Cadence[];
  rules: { weekly_min: number; weekly_max: number; close_days: number };
}

export interface PlanWarning {
  code: "same_output" | "cadence" | "silent_same_day" | "too_similar";
  message: string;
}

export interface Plan extends TodoSource {
  plan_id: string;
  platform: Platform;
  /** ISO time */
  planned_at: string;
  status: "planned" | "done" | "skipped";
  post_id: string | null;
  name: string;
  platform_name: string;
  link: string;
  warnings: PlanWarning[];
}

export interface NewPlan extends TodoSource {
  platform: Platform;
  planned_at: string;
}
