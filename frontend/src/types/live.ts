export type LiveStatus = "uploaded" | "running" | "ready" | "failed";

export interface LiveCandidate {
  /** stable id: product@second for a found stretch, mN for one added by hand */
  id: string;
  source: "auto" | "manual";
  product_id: string | null;
  title: string;
  start: number;
  end: number;
  seconds: number;
  /** how many times the product is named in the stretch */
  mentions: number;
  /** mentions per 100 words said in the stretch */
  density: number;
  /** share of the stretch's sentences that name the product */
  share: number;
  text: string;
}

export interface LiveClip {
  n: number;
  candidate_id: string;
  product_id: string | null;
  title: string;
  start: number;
  end: number;
  seconds: number;
  caption: string;
  hashtags: string[];
  search_keyword: string;
  /** words TikTok does not allow that the clip says */
  flagged: string[];
  options: { captions: boolean; music: boolean; price: boolean; ad_label: boolean };
  checklist: string[];
}

export interface LiveRecord {
  live_id: string;
  status: LiveStatus;
  message: string;
  title: string;
  seconds: number | null;
  language: string | null;
  /** the speech has been transcribed */
  transcribed: boolean;
  candidates: LiveCandidate[];
  clips: LiveClip[];
  created_at: string;
}

export interface LiveCutOptions {
  captions: boolean;
  music: boolean;
  price: boolean;
  ad_label: boolean;
}
