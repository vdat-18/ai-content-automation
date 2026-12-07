import { useState } from "react";
import { ErrorNote } from "../../components/ui";
import { useKeywordSeeds, useSeedIdeas } from "../../hooks/useCaptures";
import { useBriefs } from "../../hooks/useStudio";
import { useTrendActions } from "../../hooks/useTrends";
import type { BriefRecord } from "../../types/studio";
import type { SuggestionKind } from "../../types/captures";

const KINDS: Record<SuggestionKind, string> = { suggestion: "Search box", others_searched: "Others searched", related: "Related" };
const keywordOf = (record: BriefRecord) => (record.brief as { search_keyword?: string }).search_keyword ?? "";
const searchLink = (seed: string) => `https://www.tiktok.com/search?q=${encodeURIComponent(seed)}`;

/** Suggestions TikTok's own search showed for queries you typed, read with the extension button
 * “Send these search suggestions”. TikTok gives no search volume; a term shown on more captures is
 * only shown more often. */
export function SearchSuggestions() {
  const seeds = useKeywordSeeds();
  const ideas = useSeedIdeas();
  const briefs = useBriefs();
  const { applyKeyword } = useTrendActions();
  const [project, setProject] = useState("");
  const record = (briefs.data ?? []).find((item) => item.product_id === project);
  return (
    <section className="card stack" style={{ padding: 18 }}>
      <h2>Search suggestions from TikTok</h2>
      <p className="small muted">
        Open TikTok search for one of the phrases below, wait for the results and press “Send these search suggestions” in the extension. What TikTok suggests while people type, and its related searches, are phrases shoppers really search; TikTok does not show how often.
      </p>
      {(ideas.data ?? []).length > 0 && (
        <div className="stack" style={{ gap: 6 }}>
          <span className="small">Phrases to try, from your collected products:</span>
          <div className="row">
            {(ideas.data ?? []).map((idea) => (
              <a key={idea.seed} className="pill pill-quiet" href={searchLink(idea.seed)} target="_blank" rel="noopener noreferrer" title={idea.kind === "title" ? "From a product title" : "From a product category"}>
                {idea.seed}
              </a>
            ))}
          </div>
        </div>
      )}
      <label className="field" style={{ maxWidth: 420 }}>
        Video
        <select className="input" value={project} onChange={(event) => setProject(event.target.value)}>
          <option value="">Choose a video with a script</option>
          {(briefs.data ?? []).map((item) => (
            <option key={item.product_id} value={item.product_id}>{`${item.brief.title || item.product_id}${keywordOf(item) ? ` — now “${keywordOf(item)}”` : ""}`}</option>
          ))}
        </select>
      </label>
      <ErrorNote error={applyKeyword.error ?? briefs.error ?? seeds.error ?? ideas.error} />
      {(seeds.data ?? []).map((entry) => (
        <div key={entry.seed} className="stack" style={{ gap: 6 }}>
          <strong>{entry.seed}</strong>
          <span className="small muted">{`${entry.captures} ${entry.captures === 1 ? "capture" : "captures"}, last ${entry.captured_at.slice(0, 10)}`}</span>
          <table className="table small">
            <thead><tr><th>Suggestion</th><th>Where</th><th>Seen</th><th /></tr></thead>
            <tbody>
              {entry.suggestions.map((item) => (
                <tr key={item.term}>
                  <td>{item.term}</td>
                  <td>{KINDS[item.kind]}</td>
                  <td>{item.seen}</td>
                  <td>
                    <button className="btn btn-sm" disabled={!record || applyKeyword.isPending || keywordOf(record) === item.term} onClick={() => record && applyKeyword.mutate({ record, keyword: item.term })}>
                      Use as search keyword
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </section>
  );
}
