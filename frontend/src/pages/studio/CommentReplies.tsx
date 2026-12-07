import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { useState } from "react";
import { useLocation } from "react-router-dom";
import { OriginalityNote } from "../../components/OriginalityNote";
import { ErrorNote, Spinner } from "../../components/ui";
import { API } from "../../hooks/useStudio";
import { getJson, postJson } from "../../services/http";

type CommentReply = {
  id: string;
  question: string;
  answerable: boolean;
  answer: string;
  missing: string;
  problems: string[];
  built: boolean;
};

/** One saved reply: its answer can be edited before the video is made. */
function ReplyItem({ productId, reply }: { productId: string; reply: CommentReply }) {
  const client = useQueryClient();
  const [answer, setAnswer] = useState(reply.answer);
  const build = useMutation({
    mutationFn: () => postJson<{ video: string }>(`${API}/${productId}/replies/${reply.id}/video`, { answer }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["replies", productId] }),
  });
  const video = `${API}/${productId}/replies/${reply.id}/video`;
  return (
    <div className="caption-box stack">
      <p>
        <span className="pill">Question</span> {reply.question}
      </p>
      {!reply.answerable && (
        <p className="small">
          The product data and the script do not answer this{reply.missing ? `: ${reply.missing}` : ""}. Film yourself answering it, or write the answer below if you know it.
        </p>
      )}
      <label className="field">
        <span className="small">Answer the AI voice reads (edit it before making the video)</span>
        <textarea rows={3} value={answer} onChange={(event) => setAnswer(event.target.value)} />
      </label>
      {answer === reply.answer && reply.problems.length > 0 && <p className="small">{`Change before making the video: ${reply.problems.join("; ")}.`}</p>}
      <div className="row">
        <button className="btn btn-sm" disabled={!answer.trim() || build.isPending} onClick={() => build.mutate()}>
          {build.isPending ? <><Spinner />Making…</> : reply.built ? "Make the video again" : "Make the reply video"}
        </button>
      </div>
      {reply.built && (
        <>
          <div className="row">
            <video key={`${reply.id}-${build.submittedAt}`} src={video} controls playsInline preload="metadata" aria-label={`Reply video for ${reply.id}`} style={{ maxHeight: 240 }} />
            <a className="btn btn-sm" href={`${video}?download=true`}><Download size={14} aria-hidden="true" />Download</a>
          </div>
          <OriginalityNote url={`${API}/${productId}/originality?output=${reply.id}`} version={String(build.submittedAt)} />
        </>
      )}
      <ErrorNote error={build.error} />
    </div>
  );
}

/** Answer a viewer's question with a short video read over the clips already made: no new clip. */
export function CommentReplies({ productId }: { productId: string }) {
  const client = useQueryClient();
  const key = ["replies", productId];
  // A comment sent from the Results page arrives in the navigation state, not in the address
  const [comment, setComment] = useState((useLocation().state as { comment?: string } | null)?.comment ?? "");
  const replies = useQuery({ queryKey: key, queryFn: ({ signal }) => getJson<CommentReply[]>(`${API}/${productId}/replies`, signal) });
  const write = useMutation({
    mutationFn: () => postJson<CommentReply>(`${API}/${productId}/replies`, { comment }),
    onSuccess: () => {
      setComment("");
      return client.invalidateQueries({ queryKey: key });
    },
  });
  return (
    <div className="card pad stack">
      <h2>Answer a comment with a video</h2>
      <p className="muted small">
        Paste a question viewers ask under your video. The AI answers only from the product data and the script, and says so when they do not answer it.
        The video reuses up to 3 of your clips with one new voice reading, captions at the bottom, no stickers, and the top of the picture left free for TikTok&apos;s comment sticker.
      </p>
      <label className="field">
        <span className="small">Question from a comment (leave out the person&apos;s name)</span>
        <textarea rows={2} value={comment} onChange={(event) => setComment(event.target.value)} placeholder="Da dầu dùng được không shop?" />
      </label>
      <div>
        <button className="btn" disabled={!comment.trim() || write.isPending} onClick={() => write.mutate()}>
          {write.isPending ? "Writing…" : "Write the answer"}
        </button>
      </div>
      <ErrorNote error={write.error ?? replies.error} />
      {(replies.data ?? []).slice().reverse().map((reply) => (
        <ReplyItem key={`${reply.id}-${reply.answer}`} productId={productId} reply={reply} />
      ))}
      <p className="muted small">
        To post: in TikTok, open the comment, tap “Reply with video” (Trả lời bằng video), upload this video and keep the comment sticker at the top. Turn on the AI-generated content label: the voice is made with AI.
      </p>
    </div>
  );
}
