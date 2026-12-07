import type { BriefRecord, HookType, Keyframe, PipelineRun, VideoFormat } from "../types/studio";

/** How the story is told; hands using the product and tutorials get the most views on TikTok Shop. */
export const VIDEO_FORMATS: Record<VideoFormat, { label: string; note: string }> = {
  review: { label: "Personal review", note: "One shopper tries it and says honestly what they see." },
  hands_on: { label: "Hands using the product", note: "Close-ups of hands using the product, step after step." },
  tutorial: { label: "Step-by-step tutorial", note: "Each scene is one numbered step of real use." },
  unboxing: { label: "Unboxing", note: "Opening the box, every item in it, then the first use." },
  before_after: { label: "Before and after", note: "Only for a product with a result you can see. Otherwise the AI refuses and you pick another format." },
};
export const HOOK_TYPES: Record<HookType, string> = { shock: "Shock", story: "Story", bold_claim: "Bold claim", question: "Question", pain_point: "Pain point" };

export type StepId = "idea" | "images";
export const STEPS: { id: StepId; label: string }[] = [
  { id: "idea", label: "Idea" },
  { id: "images", label: "Scenes and video" },
];

/** What the server is doing, in words a marketer uses. */
export function friendlyStep(step: string): string {
  const text = step.toLowerCase();
  if (text.includes("storyboard") || text.includes("reference")) return "Writing your script";
  if (text.includes("master")) return "Creating the first image";
  if (text.includes("keyframe")) return "Creating the other scenes";
  if (text.includes("clip")) return "Filming the scenes";
  if (text.includes("voice")) return "Recording the voice-over";
  if (text.includes("stitching")) return "Putting the video together";
  if (text.includes("caption")) return "Writing the caption";
  if (text.includes("free slot")) return "Waiting its turn in the batch";
  return "Getting started";
}

/** The last run did not finish: it needs a look, failed, or was cut off by a restart. */
export const runStopped = (run: PipelineRun | undefined) => !!run && ["paused", "failed", "interrupted"].includes(run.status);

/** The AI check could not run, so a person has to look at the picture or clip. */
export const isUnchecked = (problem: string) => problem.startsWith("Not checked");

/** What to tell the person about the AI check of one picture or clip. */
export const checkNote = (problem: string) => (problem ? (isUnchecked(problem) ? problem : `The AI suggests a second look: ${problem}`) : "The AI check found no problem");

export function imagesApproved(brief: BriefRecord | null | undefined, keyframes: Keyframe[]): boolean {
  const shots = brief?.brief.shots?.length ?? 0;
  return shots > 0 && Array.from({ length: shots }, (_, index) => keyframes.find((k) => k.shot_index === index)?.status === "approved").every(Boolean);
}

export function doneSteps(brief: BriefRecord | null | undefined, keyframes: Keyframe[], hasVideo: boolean): Record<StepId, boolean> {
  return { idea: !!brief, images: hasVideo };
}

/** The step a person most likely wants next: scenes and video are one page. */
export const suggestedStep = (brief: BriefRecord | null | undefined): StepId => (brief ? "images" : "idea");

/** A product can have many videos: the id of a video is the product id, then "-v" and a suffix. */
export const productOf = (projectId: string) => projectId.split("-v")[0];
export const newProjectId = (productId: string) => `${productId}-v${Date.now().toString(36)}`;

export const toNumber = (value: number | string | null | undefined) => Number(String(value ?? 0).replace(/[.,]/g, "")) || 0;
export const vnd = (value: string | null | undefined) => (value ? `${toNumber(value).toLocaleString("en-US")} ₫` : "");

/** A run that is going on or waiting in the batch queue for a free slot. */
export const runBusy = (run: { status: string } | undefined) => run?.status === "running" || run?.status === "queued";

const PLATFORM_NAMES: Record<string, string> = { tiktok: "TikTok", facebook: "Facebook", instagram: "Instagram", youtube: "YouTube" };
export const platformName = (platform: string) => PLATFORM_NAMES[platform] ?? platform;
