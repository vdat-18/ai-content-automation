import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ErrorNote, Spinner } from "../../components/ui";
import { API } from "../../hooks/useStudio";
import { getJson, postJson } from "../../services/http";
import type { ReviewInsights, ReviewTheme } from "../../types/studio";

const KINDS: Record<string, string> = { want: "Wants", fear: "Worries", complaint: "Complaint", praise: "Praise" };

/** The idea text a theme gives the script: the angle, the hook and the buyers' own words. */
const ideaOf = (theme: ReviewTheme) =>
  [
    `Selling angle from buyers' reviews: ${theme.angle}`,
    theme.hook && `Open with: "${theme.hook}"`,
    `Buyers say: ${theme.quotes.map((quote) => `"${quote}"`).join(", ")}`,
  ]
    .filter(Boolean)
    .join(" ");

/** Paste reviews or comments (or take the ones captured from the product page); the AI finds what
 * buyers repeat and turns it into angles for the script. */
export function ReviewAngles({ productId, captured, onUse }: { productId: string; captured: string[]; onUse: (idea: string) => void }) {
  const client = useQueryClient();
  const key = ["reviews", productId];
  const [text, setText] = useState("");
  const saved = useQuery({ queryKey: key, queryFn: ({ signal }) => getJson<ReviewInsights | null>(`${API}/${productId}/reviews`, signal) });
  const mine = useMutation({
    mutationFn: () => postJson<ReviewInsights>(`${API}/${productId}/reviews`, { text }),
    onSuccess: (data) => {
      client.setQueryData(key, data);
      setText("");
    },
  });
  const themes = saved.data?.themes ?? [];
  return (
    <section className="card pad stack" aria-labelledby="reviews">
      <h2 id="reviews">What buyers say <span className="muted" style={{ fontWeight: 400, fontSize: 15 }}>(optional)</span></h2>
      <p className="muted small">
        Paste reviews from the product page or comments under videos, one per line. The AI finds what buyers repeat and gives you an angle and an opening line in their words.
        What you paste is not kept, and names are taken out before the AI reads it.
      </p>
      <textarea rows={5} value={text} onChange={(event) => setText(event.target.value)} placeholder={"Thoa mỏng nhẹ, không bết\nMùi hơi hắc lúc đầu\nĐi nắng cả ngày không bị đỏ"} aria-label="Reviews or comments" />
      {captured.length > 0 && (
        <p className="small">
          <button className="btn btn-sm" onClick={() => setText(captured.concat(text.trim() ? [text.trim()] : []).join("\n\n"))}>
            {`Add the ${captured.length} reviews from the product page`}
          </button>{" "}
          <span className="muted">The page shows only its first reviews; add comments from your videos for more.</span>
        </p>
      )}
      <div>
        <button className="btn" disabled={!text.trim() || mine.isPending} onClick={() => mine.mutate()}>
          {mine.isPending ? <><Spinner />Reading…</> : "Find selling angles"}
        </button>
      </div>
      <ErrorNote error={mine.error ?? saved.error} />
      {saved.data && themes.length === 0 && <p className="muted small">No theme came up in several reviews. Paste more of them.</p>}
      {themes.map((theme) => (
        <div className="caption-box stack" key={theme.label}>
          <p>
            <span className="pill">{KINDS[theme.kind] ?? theme.kind}</span> <strong>{theme.label}</strong>{" "}
            <span className="muted small">{`· in ${theme.mentions} of ${saved.data?.reviews ?? 0} reviews`}</span>
          </p>
          <p className="muted small">{theme.quotes.map((quote) => `“${quote}”`).join(" · ")}</p>
          <p>{theme.angle}</p>
          {theme.hook && <p className="small">{`Opening line: ${theme.hook}`}</p>}
          {theme.flags.length > 0 && <div className="notice notice-warn small">{`TikTok does not allow: ${theme.flags.join(", ")}. Change it in the script.`}</div>}
          <div>
            <button className="btn btn-sm" onClick={() => onUse(ideaOf(theme))}>Use this angle</button>
          </div>
        </div>
      ))}
    </section>
  );
}
