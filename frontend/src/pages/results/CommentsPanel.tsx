import { useState } from "react";
import { Link } from "react-router-dom";
import { ErrorNote } from "../../components/ui";
import { usePostComments } from "../../hooks/useCaptures";
import type { CommentEntry } from "../../types/captures";
import type { Post } from "../../types/results";

/** A pinned comment to finish by hand: the question, then room for the answer you know is true. */
const pinnedText = (question: string) => `Hỏi: ${question}\nĐáp: `;

function CommentRow({ comment, post }: { comment: CommentEntry; post: Post }) {
  const [copied, setCopied] = useState(false);
  const copy = () => void navigator.clipboard.writeText(pinnedText(comment.text)).then(() => setCopied(true));
  return (
    <li className="stack" style={{ gap: 6 }}>
      <span>{comment.text}</span>
      <div className="row small">
        <span className="muted">{`${comment.likes ?? 0} likes${comment.time_text ? ` · ${comment.time_text}` : ""}`}</span>
        {/* A dub has no studio project, so no reply video can be made from it */}
        {post.source_kind !== "dub" && (
          <Link className="btn btn-sm" to={`/studio/${post.source_id}`} state={{ comment: comment.text }}>Make a reply video</Link>
        )}
        <button className="btn btn-sm" onClick={copy}>{copied ? "Copied" : "Use as pinned comment"}</button>
      </div>
    </li>
  );
}

/** What viewers ask and doubt under a post, from comments read with the extension button
 * “Send these comments”; grouped with word lists, not a model, so scan it rather than trust it. */
export function CommentsPanel({ post }: { post: Post }) {
  const [open, setOpen] = useState(false);
  const comments = usePostComments(post.post_id, open);
  const data = comments.data;
  return (
    <details onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className="small">Comments</summary>
      <div className="stack" style={{ marginTop: 10 }}>
        <ErrorNote error={comments.error} />
        {data && data.total === 0 && <p className="small muted">No comments yet. Open this video on TikTok, scroll until its comments show and press “Send these comments” in the extension.</p>}
        {data && data.total > 0 && (
          <>
            <div className="row small">
              <span className="pill pill-quiet">{`${data.total} comments`}</span>
              <span className="pill pill-quiet">{`${data.questions} questions, ${data.unanswered_questions} unanswered`}</span>
              <span className={`pill ${data.unanswered_doubts ? "pill-warn" : "pill-quiet"}`}>{`${data.doubts} doubting, ${data.unanswered_doubts} unanswered`}</span>
              {data.topics.map((topic) => <span key={topic.topic} className="pill pill-quiet">{`${topic.label}: ${topic.count}`}</span>)}
            </div>
            {data.top_unanswered.length > 0 && (
              <div className="stack" style={{ gap: 6 }}>
                <strong className="small">Top unanswered questions</strong>
                <ul className="stack">{data.top_unanswered.map((comment) => <CommentRow key={comment.comment_id} comment={comment} post={post} />)}</ul>
              </div>
            )}
            {data.top_doubts.length > 0 && (
              <div className="stack" style={{ gap: 6 }}>
                <strong className="small">Comments that doubt the product</strong>
                <ul className="stack">{data.top_doubts.map((comment) => <CommentRow key={comment.comment_id} comment={comment} post={post} />)}</ul>
              </div>
            )}
          </>
        )}
      </div>
    </details>
  );
}
