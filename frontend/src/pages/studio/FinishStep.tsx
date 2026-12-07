import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Download } from "lucide-react";
import { useState } from "react";
import { OriginalityNote } from "../../components/OriginalityNote";
import { PreflightCard } from "../../components/PreflightCard";
import { ErrorNote, PostingChecklist } from "../../components/ui";
import { API, useVideoInfo } from "../../hooks/useStudio";
import { getJson, postJson } from "../../services/http";
import type { BriefRecord, PostPackage } from "../../types/studio";
import { CommentReplies } from "./CommentReplies";
import { CoverPicker } from "./CoverPicker";
import { HookVariants } from "./HookVariants";
import { SilentVersion } from "./SilentVersion";
import { webUrl } from "../../lib/links";

type Usage = { by_operation: { key: string; request_count: number }[] };
const USED = { keyframe: "images", clip: "clips", voiceover: "voice readings" } as Record<string, string>;
const linkKey = (productId: string) => `aic-affiliate-${productId}`;
const readLink = (productId: string) => {
  try {
    return window.localStorage.getItem(linkKey(productId)) ?? "";
  } catch {
    return "";
  }
};

export function FinishStep({ productId, record, hasVideo }: { productId: string; record: BriefRecord; hasVideo: boolean }) {
  const client = useQueryClient();
  const [copied, setCopied] = useState("");
  const [link, setLink] = useState(() => readLink(productId));
  const [review, setReview] = useState("");
  const pack = record.brief.post_package;
  const usage = useQuery({ queryKey: ["usage", productId], queryFn: ({ signal }) => getJson<Usage>(`/api/v1/ai-usage/summary?correlation_id=${productId}`, signal) });
  const used = (usage.data?.by_operation ?? []).filter((item) => USED[item.key]);
  const track = useVideoInfo(productId).data?.music_track;
  const licensed = track?.licence && track.licence !== "unknown";

  const writePack = useMutation({
    mutationFn: () => postJson<PostPackage>(`${API}/${productId}/post-package`),
    onSuccess: () => client.invalidateQueries({ queryKey: ["brief", productId] }),
  });
  const sendReview = useMutation({
    mutationFn: () => postJson<{ status: string }>(`${API}/${productId}/feedback`, { text: review.trim(), asset_type: "brief" }),
    onSuccess: () => setReview(""),
  });

  const copy = (key: string, text: string) => {
    void navigator.clipboard?.writeText(text).then(() => {
      setCopied(key);
      window.setTimeout(() => setCopied(""), 1800);
    });
  };
  const saveLink = (value: string) => {
    setLink(value);
    try {
      window.localStorage.setItem(linkKey(productId), value);
    } catch {
      /* the link is just not remembered */
    }
  };

  // Before the video exists, everything is on the scenes page above
  if (!hasVideo) return null;

  const withLink = (text: string) => (link.trim() ? `${text}\n${link.trim()}` : text);
  const copyBox = (key: string, label: string, text?: string) =>
    text ? (
      <div className="caption-box">
        <p><span className="muted small">{label}</span><br />{text}</p>
        <button className="btn btn-sm" onClick={() => copy(key, text)}><Copy size={14} aria-hidden="true" />{copied === key ? "Copied" : "Copy"}</button>
      </div>
    ) : null;
  return (
    <>
      <header className="page-head"><div><h1>Your video is ready</h1><p>Watch it, download it and post it on TikTok.</p></div></header>
      <div className="finish">
        <div className="stack" style={{ alignItems: "center", flex: "0 0 300px" }}>
          <div className="phone"><div className="screen"><video src={`${API}/${productId}/video`} poster={`${API}/${productId}/cover`} controls playsInline /></div></div>
        </div>

        <div className="right">
          <div className="card pad stack">
            <div className="row">
              <span className="pill">{`${record.brief.shots?.length ?? 0} scenes`}</span>
              <span className="pill">With voice-over</span>
            </div>
            {used.length > 0 && <p className="muted small">{`Made with ${used.map((item) => `${item.request_count} ${USED[item.key]}`).join(", ")}`}</p>}
            <div className="row">
              <a className="btn btn-primary btn-lg" href={`${API}/${productId}/video?download=true`}><Download size={18} aria-hidden="true" />Download video</a>
              {track && <a className="btn btn-lg" href={`${API}/${productId}/video?download=true&music=false`}><Download size={18} aria-hidden="true" />Download without music</a>}
              <a className="btn btn-lg" href={`${API}/${productId}/cover?download=true`}>Download cover picture</a>
            </div>
            <OriginalityNote url={`${API}/${productId}/originality`} />
            <PreflightCard url={`${API}/${productId}/preflight`} originalityUrl={`${API}/${productId}/originality`} productId={productId} />
            {track && (
              <>
                <p className="muted small">Posting from a business account? Download the version without music and pick a sound from TikTok's Commercial Music Library in the app.</p>
                <p className={licensed ? "muted small" : "notice notice-warn"}>
                  {licensed
                    ? `Music: ${track.title}, licence ${track.licence} (${track.source})`
                    : `Music: ${track.title}, licence not known. Post the version without music.`}
                  {licensed && webUrl(track.url) && <> <a href={webUrl(track.url)} target="_blank" rel="noreferrer">Licence</a></>}
                </p>
              </>
            )}
            <div className="stack">
              <label className="field">
                <span className="small">What would make the next video better?</span>
                <textarea rows={2} value={review} onChange={(event) => setReview(event.target.value)} placeholder="For example: the opening was slow, start with a question." />
              </label>
              <div className="row">
                <button className="btn btn-sm" disabled={!review.trim() || sendReview.isPending} onClick={() => sendReview.mutate()}>Send to AI memory</button>
                {sendReview.isSuccess && <span className="muted small">{sendReview.data?.status === "approved" ? "Saved as a rule. The AI uses it from the next video." : "Sent. It waits in AI memory until the AI can turn it into a rule."}</span>}
              </div>
              <ErrorNote error={sendReview.error} />
            </div>
          </div>

          <HookVariants productId={productId} />

          <CoverPicker productId={productId} />
          <SilentVersion productId={productId} />

          <CommentReplies productId={productId} />

          <div className="card pad stack">
            <h2>Caption and hashtags</h2>
            {pack ? (
              <>
                {pack.captions.map((caption, index) => (
                  <div className="caption-box" key={index}>
                    <p>{caption}</p>
                    <button className="btn btn-sm" onClick={() => copy(`c${index}`, withLink(caption))}><Copy size={14} aria-hidden="true" />{copied === `c${index}` ? "Copied" : link.trim() ? "Copy with link" : "Copy"}</button>
                  </div>
                ))}
                <div className="caption-box">
                  <p>{pack.hashtags.join(" ")}</p>
                  <button className="btn btn-sm" onClick={() => copy("tags", pack.hashtags.join(" "))}><Copy size={14} aria-hidden="true" />{copied === "tags" ? "Copied" : "Copy"}</button>
                </div>
                {(pack.flagged ?? []).length > 0 && (
                  <div className="notice notice-error" role="alert">
                    {`Words TikTok does not allow: ${(pack.flagged ?? []).map((item) => `${item.where} (${item.words.join(", ")})`).join("; ")}. Change them before you post.`}
                  </div>
                )}
                {copyBox("keyword", "Search phrase shoppers type in TikTok search", pack.search_keyword)}
                {copyBox("cover", "Cover text", pack.cover_text)}
                {copyBox("pin", "Comment to pin", pack.pinned_comment)}
                {copyBox("playlist", `TikTok playlist: add this video (Phần ${pack.series_part}) to it`, pack.playlist)}
                {(pack.search_problems ?? []).length > 0 && (
                  <div className="notice notice-warn">{`Search phrase: ${(pack.search_problems ?? []).join("; ")}.`}</div>
                )}
                <PostingChecklist steps={pack.checklist} />
                <label className="field">Your affiliate link<input type="text" value={link} onChange={(event) => saveLink(event.target.value)} placeholder="Paste your link here" /></label>
                {pack.facebook && pack.youtube && (
                  <>
                    <h2>Facebook, Instagram and YouTube</h2>
                    <p className="muted small">Upload the clean video from here, never a video downloaded from TikTok. These texts have no product link.</p>
                    {copyBox("fb", "Facebook and Instagram Reels caption", pack.facebook.caption)}
                    {copyBox("yt-title", "YouTube Shorts title", pack.youtube.title)}
                    {copyBox("yt-text", "YouTube Shorts description", pack.youtube.description)}
                    <PostingChecklist steps={pack.cross_post_checklist} />
                  </>
                )}
                <div><a className="btn" href={`${API}/${productId}/post-package.zip`}><Download size={16} aria-hidden="true" />Download posting pack</a></div>
              </>
            ) : (
              <>
                <p className="muted">The AI writes a caption and hashtags that match your video.</p>
                <div><button className="btn btn-primary" disabled={writePack.isPending} onClick={() => writePack.mutate()}>{writePack.isPending ? "Writing…" : "Write caption and hashtags"}</button></div>
              </>
            )}
            <ErrorNote error={writePack.error} />
          </div>
        </div>
      </div>
    </>
  );
}
