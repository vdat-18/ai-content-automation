import type { HookType, VideoFormat } from "./studio";

export type Platform = "tiktok" | "facebook" | "instagram" | "youtube";
export type SourceKind = "video" | "hook" | "carousel" | "reply" | "silent" | "dub" | "live";

export interface Metrics {
  views: number | null;
  likes: number | null;
  comments: number | null;
  shares: number | null;
  saves: number | null;
  avg_watch_seconds: number | null;
  /** percentages 0-100 */
  completion_rate: number | null;
  search_share: number | null;
  for_you_share: number | null;
  new_followers: number | null;
  orders: number | null;
  gmv: number | null;
}

export interface Snapshot extends Metrics {
  snapshot_id: string;
  post_id: string;
  captured_at: string;
  source: "form" | "csv" | "extension";
}

export interface PostAttributes {
  platform: Platform;
  post_url: string;
  posted_at: string;
  hook_text: string;
  selling_angle: string;
  music: boolean | null;
  search_keyword: string;
  duration_seconds: number | null;
  /** from the brief when left empty; "" when unknown */
  video_format: VideoFormat | "";
  hook_type: HookType | "";
}

export interface Account {
  account_id: string;
  /** such as @shop_a */
  label: string;
  platform: Platform;
  /** a free note about what the account posts about */
  niche: string;
}

export interface Post extends PostAttributes {
  post_id: string;
  /** null: not assigned to an account, so grouped by platform */
  account_id: string | null;
  account_label: string | null;
  source_kind: SourceKind;
  /** a studio project id, a dub id or a LIVE recording id */
  source_id: string;
  /** hook_N, reply_N or clip_N (a LIVE clip) */
  variant_id: string | null;
  platform_post_id: string | null;
  source_label: string;
  age_days: number;
  snapshots: Snapshot[];
  latest: Snapshot | null;
  /** views of the first snapshot taken a day or more after posting */
  reference_views: number | null;
  /** reference views divided by the baseline of its account (its platform while it has none) */
  ratio: number | null;
  daily_views: number[];
  flag: { reason: "low" | "falling"; action: "new_hook" | "reply_video" | "new_cover_keyword"; advice: string } | null;
}

export interface WinsRow {
  value: string;
  posts: number;
  median_ratio: number;
  few: boolean;
}

export interface Ledger {
  posts: Post[];
  /** keyed by account id, or by platform name for posts without an account */
  baselines: Record<string, { median_views: number; posts: number; account_id: string | null; platform: Platform; label: string }>;
  accounts: Account[];
  wins: { attribute: string; label: string; rows: WinsRow[] }[];
  rules: { few_posts: number; low_ratio: number; review_days: number; early_exit_completion: number };
}

export type NewPost = Partial<PostAttributes> & Pick<PostAttributes, "platform" | "post_url" | "posted_at"> & {
  source_kind: SourceKind;
  source_id: string;
  variant_id?: string;
  account_id?: string;
};

export interface LearnReport {
  created: number;
  refreshed: number;
  /** patterns whose rule was already approved, rejected or turned off */
  decided: number;
  /** result-based rules waiting for approval */
  waiting: number;
}

export interface ImportReport {
  matched_columns: Record<string, string>;
  ignored_columns: string[];
  has_post_column: boolean;
  rows: number;
  imported: number;
  unmatched: { line: number | null; post: string | null; reason: string }[];
}
