export type DubStatus = "uploaded" | "running" | "translated" | "ready" | "failed";

export interface DubPiece {
  start: number;
  end: number;
  slot: number;
  text: string;
  vi: string;
}

export interface DubPackage {
  captions: string[];
  hashtags: string[];
  credit: string;
  ai_label_reminder: string;
  too_fast_pieces: number[];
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
  created_at: string;
}
