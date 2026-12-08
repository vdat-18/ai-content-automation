export type VideoFormat = "review" | "hands_on" | "tutorial" | "unboxing" | "before_after";
export type HookType = "shock" | "story" | "bold_claim" | "question" | "pain_point";
export type SeriesPart = { project_id: string; part: number; title: string; selling_angle: string; format: VideoFormat | ""; hook_type: HookType | "" };
/** A product whose videos are numbered parts: Phần 1, 2, 3... */
export type Series = { product_id: string; enabled: boolean; playlist_name: string; parts: SeriesPart[] };
export type Shot = {
  role: string;
  description: string;
  keyframe_prompt: string;
  motion_prompt: string;
  delivery?: "narrated" | "talking";
  on_screen_text: string;
  voiceover: string;
};
export type ReviewTheme = { kind: string; label: string; quotes: string[]; mentions: number; angle: string; hook: string; flags: string[] };
export type ReviewInsights = { mined_at: string; reviews: number; themes: ReviewTheme[] };
export type PhotoPostInfo = { made_at: string; slides: number; flagged: string[] };
export type BatchResult = { product_id: string; status: "queued" | "skipped"; message: string };
export type CostStep = { backend: string; requests: number; failed: number; vnd: number | null };
export type CostLedger = { product_id: string; title: string | null; finished: boolean; steps: Record<string, CostStep>; vnd: number; unpriced_requests: number; remade: Record<string, number> };
export type HookOption = { id: string; angle: string; text: string; built: boolean };
export type PostPackage = {
  captions: string[];
  hashtags: string[];
  product_url: string;
  ai_label_reminder?: string;
  flagged?: { where: string; words: string[] }[];
  checklist?: string[];
  // written since the search phrase was added; an older package has none of these
  search_keyword?: string;
  cover_text?: string;
  pinned_comment?: string;
  search_problems?: string[];
  facebook?: { caption: string };
  youtube?: { title: string; description: string };
  cross_post_checklist?: string[];
  // only for a part of a numbered series
  series_part?: number;
  playlist?: string;
};
export type Brief = {
  title: string;
  script?: string;
  shots?: Shot[];
  post_package?: PostPackage;
  with_person?: boolean;
  shot_references?: (string | null)[];
  // written since video formats were added; an older brief has none of these
  format?: VideoFormat;
  hook_type?: HookType | "";
  series_part?: number;
};
export type BriefRecord = { product_id: string; user_idea: string; brief: Brief; status: "draft" | "approved" };
export type Keyframe = { shot_index: number; status: "ready" | "approved" | "rejected" | "failed"; attempts: number; error: string | null; qa_problem: string };
export type Clip = { shot_index: number; status: "processing" | "ready" | "failed"; seconds: number; attempts: number; error: string | null; qa_problem: string };
export type PipelineRun = { status: "idle" | "queued" | "running" | "paused" | "failed" | "interrupted" | "done"; step: string; message: string };
export type Product = {
  product_id: string;
  title: string | null;
  url: string;
  price: { sale: string | null };
  sold_count: number | string | null;
  rating: number | string | null;
  seller: { name: string | null };
  images: string[];
  category?: string;
  reviews?: string[];
};
export type OutputItem = {
  product_id: string;
  title: string | null;
  product_title: string | null;
  image: string | null;
  built_at: string | null;
  seconds: number | null;
  shots: number;
  has_cover: boolean;
};
export type MusicTrack = { title: string; source?: string; licence?: string; url?: string };
// music_track is absent for a video made before the version without music was kept
export type VideoInfo = { exists: boolean; voiceover: boolean; voice_id: string; music_track?: MusicTrack | null };
export type RunEvent = { id: number; at: string; step: string; shot_index: number | null; status: string; message: string };
export type Persona = { id: string; name: string; photos: number; attempts: number; default: boolean };
// How much a finished output repeats the user's other outputs; the texts are Vietnamese (the
// checklist) and `en` holds the same in English (the screen)
export type Originality = {
  level: "different" | "near" | "duplicate";
  verdict: string;
  percent: number;
  match: { output_id: string; kind: string; name: string } | null;
  reasons: string[];
  fixes: string[];
  hook_note: string;
  compared: number;
  en?: { verdict: string; reasons: string[]; fixes: string[]; hook_note: string };
};
// The "Ready to post?" checks of one output; fix_step is the studio step that fixes a check
export type PreflightCheck = {
  id: string;
  label: string;
  status: "pass" | "warn" | "fail";
  reason: string;
  fix_step: "idea" | "images" | null;
  fix_where: string;
};
export type Preflight = {
  verdict: "Ready" | "Ready with warnings" | "Fix first";
  counts: { pass: number; warn: number; fail: number };
  checks: PreflightCheck[];
};
