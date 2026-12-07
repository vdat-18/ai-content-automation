export type SampleStatus = "requested" | "received" | "posted" | "cancelled";
export type Collaboration = "open" | "target";

export interface Sample {
  sample_id: string;
  product_id: string;
  product_title: string | null;
  /** dates are YYYY-MM-DD */
  requested_on: string;
  received_on: string | null;
  post_by: string | null;
  collaboration: Collaboration;
  /** percent; with a target collaboration this is the target rate, which overrides the open one */
  commission_rate: number | null;
  status: SampleStatus;
  posted_on: string | null;
  note: string;
  days_left: number | null;
  deadline: "due_soon" | "overdue" | null;
  /** videos (studio projects) made for the product, oldest first */
  projects: string[];
  finished_videos: string[];
}

export interface SampleList {
  items: Sample[];
  default_post_days: number;
  due_soon_days: number;
}

export type SampleChanges = Partial<Pick<Sample, "requested_on" | "received_on" | "post_by" | "collaboration" | "commission_rate" | "status" | "posted_on" | "note">>;
export type NewSample = SampleChanges & { product_id: string; requested_on: string };
