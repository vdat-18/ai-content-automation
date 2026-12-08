import { useQuery } from "@tanstack/react-query";
import { getJson } from "../services/http";
import type { Originality } from "../types/studio";

/** The originality check beside a download button: a warning with the cheapest fix, never a block. */
export function OriginalityNote({ url, version }: { url: string; version?: string }) {
  const check = useQuery({
    queryKey: ["originality", url, version],
    queryFn: ({ signal }) => getJson<Originality>(url, signal),
    retry: false,
  });
  if (check.isPending) return <p className="muted small">Checking how much this repeats your other videos…</p>;
  if (check.isError) return <p className="muted small">The originality check could not run; you can still download.</p>;
  // The screen reads the English text; the Vietnamese one is for the posting checklist
  const result = { ...check.data, ...(check.data.en ?? {}) };
  if (result.level === "different") {
    return (
      <p className="muted small">
        {`Originality: ${result.verdict} (compared with ${check.data.compared} other videos and photo posts).`}
        {result.hook_note && <><br />{result.hook_note}</>}
      </p>
    );
  }
  const [cheapest, ...others] = result.fixes;
  return (
    <div className={`notice ${result.level === "duplicate" ? "notice-error" : "notice-warn"} small`} role="status">
      <div>
        <strong>{`Originality: ${result.verdict}`}</strong>
        {result.reasons.length > 0 && <ul>{result.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>}
        {cheapest && <p>{`Cheapest fix: ${cheapest}`}</p>}
        {others.length > 0 && (
          <details>
            <summary>Other fixes</summary>
            <ul>{others.map((fix) => <li key={fix}>{fix}</li>)}</ul>
          </details>
        )}
        {result.hook_note && <p>{result.hook_note}</p>}
        <p>TikTok keeps reused content out of For You. You can still download it.</p>
      </div>
    </div>
  );
}
