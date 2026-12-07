export type DubStatus = "uploaded" | "running" | "translated" | "ready" | "failed";

export interface DubPiece {
  start: number;
  end: number;
  slot: number;
  text: string;
  vi: string;
  /** words TikTok does not allow that the Vietnamese line says */
  flags?: string[];
}

export interface DubPackage {
  captions: string[];
  hashtags: string[];
  credit: string;
  ai_label_reminder: string;
  too_fast_pieces: number[];
  flagged_pieces?: number[];
  /** steps to do in the TikTok app before posting */
  checklist?: string[];
}

export interface DubRecord {
  dub_id: string;
  status: DubStatus;
  message: string;
  source_url: string;
  creator: string;
  title: string;
  source_language: string | null;
  seconds: number | null;
  segments: DubPiece[] | null;
  package: DubPackage | null;
  /** length of the person's own part that opens the video; needed to download */
  own_seconds: number | null;
  created_at: string;
}

export interface DubOptions {
  captions: boolean;
  music: boolean;
  original: boolean;
  /** draw "Quảng cáo" on the video and add #quangcao */
  ad_label: boolean;
}

export interface DubUsage {
  calls: Record<string, number>;
  costs: { currency: string; amount: string }[];
}
