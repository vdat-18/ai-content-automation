import { useCommentIdeas } from "../../hooks/useCaptures";

/** Questions viewers asked under this product's videos; "Make a video" puts "reply to it as the hook" in the idea box. */
export function CommentIdeas({ productId, onUse }: { productId: string; onUse: (seed: string) => void }) {
  const ideas = useCommentIdeas(productId).data;
  if (!ideas?.length) return null;
  return (
    <section className="card pad stack" aria-labelledby="comment-ideas">
      <div>
        <h2 id="comment-ideas">Viewer questions to answer</h2>
        <p className="muted small">From comments under your videos of this product that you have not answered yet. Answering a viewer question is a proven way to get views.</p>
      </div>
      <ul className="stack">
        {ideas.map((idea) => (
          <li key={idea.question} className="row small">
            <span style={{ flex: 1 }}>{idea.question}</span>
            <span className="muted">{`${idea.likes} likes, asked ${idea.count}x`}</span>
            <button type="button" className="btn btn-sm" onClick={() => onUse(idea.seed)}>Make a video</button>
          </li>
        ))}
      </ul>
    </section>
  );
}
