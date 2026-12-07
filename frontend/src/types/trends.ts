export type TrendSource = "fastmoss" | "kalodata" | "creative_center" | "search_insights";
export type Factor = "room" | "growth" | "commission" | "price" | "sample";

export interface ScorePart {
  factor: Factor;
  /** 0..1, null when the numbers were missing */
  value: number | null;
  detail: string;
  points: number;
  max_points: number;
}

export interface TrendProduct {
  key: string;
  name: string;
  url: string | null;
  /** TikTok Shop product id read from the row's links */
  product_ref: string | null;
  /** set when the product is also collected in the tool */
  product_id: string | null;
  product_title: string | null;
  in_sample_ledger: boolean;
  captured_at: string;
  sources: TrendSource[];
  price: number | null;
  commission_rate: number | null;
  sales_7d: number | null;
  sales_30d: number | null;
  growth_rate: number | null;
  videos: number | null;
  creators: number | null;
  livestreams: number | null;
  free_sample: boolean | null;
  score: number;
  why: ScorePart[];
}

export interface TrendKeyword {
  signal_id: string;
  source: TrendSource;
  captured_at: string;
  page_url: string;
  name: string;
  keyword_kind: "hashtag" | "keyword" | "topic" | null;
  popularity: string | null;
  popularity_change: number | null;
  posts: number | null;
  content_gap: boolean | null;
}

export interface TrendSettings {
  weights: Record<Factor, number>;
  price_min: number;
  price_max: number;
}

export interface TrendOverview {
  products: TrendProduct[];
  keywords: TrendKeyword[];
  settings: TrendSettings;
  formula: { room_full: number; growth_low: number; growth_high: number; commission_full: number };
}
