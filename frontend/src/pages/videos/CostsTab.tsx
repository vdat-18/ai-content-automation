import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ErrorNote, Skeleton } from "../../components/ui";
import { API } from "../../hooks/useStudio";
import { getJson } from "../../services/http";
import type { CostLedger } from "../../types/studio";

const STEP_NAMES: Record<string, string> = {
  keyframe: "Images",
  clip: "Clips",
  voiceover: "Voice readings",
  hooks: "Hooks",
  reviews: "Review angles",
};

const vnd = (amount: number) => `${amount.toLocaleString("en-US")} ₫`;

/** What each video cost: paid calls by step, priced where the price is known, and what was made again. */
export function CostsTab() {
  const costs = useQuery({ queryKey: ["costs"], queryFn: ({ signal }) => getJson<CostLedger[]>(`${API}/costs`, signal) });
  if (costs.isLoading) return <Skeleton />;
  if (costs.error) return <ErrorNote error={costs.error} />;
  const rows = costs.data ?? [];
  const total = rows.reduce((sum, row) => sum + row.vnd, 0);
  return (
    <div className="card pad stack">
      <p className="muted small">
        {`Known cost of all videos: ${vnd(total)}. Clips (999 ₫ each) and voice readings (20 ₫ each) are priced; images and text from the AI are counted but their price is not known yet. A clip or image made more than once per scene counts as remade.`}
      </p>
      <div style={{ overflowX: "auto" }}>
        <table className="table">
          <thead>
            <tr><th>Video</th><th>Paid calls</th><th>Remade</th><th>Known cost</th></tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.product_id}>
                <td><Link to={`/studio/${row.product_id}`}>{row.title ?? row.product_id}</Link>{row.finished ? "" : <span className="muted small"> · in progress</span>}</td>
                <td className="small">
                  {Object.entries(row.steps).map(([name, step]) => `${step.requests} ${(STEP_NAMES[name] ?? name).toLowerCase()}${step.failed ? ` (+${step.failed} failed)` : ""}`).join(", ") || "None yet"}
                </td>
                <td className="small">{Object.entries(row.remade).filter(([, count]) => count > 0).map(([name, count]) => `${count} ${(STEP_NAMES[name] ?? name).toLowerCase()}`).join(", ") || "—"}</td>
                <td>{vnd(row.vnd)}{row.unpriced_requests > 0 && <span className="muted small">{` + ${row.unpriced_requests} unpriced`}</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
