import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { getJson } from "../services/http";
import type { Originality, Preflight } from "../types/studio";

const MARK = { pass: "✓", warn: "!", fail: "✕" } as const;
const PILL = { Ready: "pill pill-ok", "Ready with warnings": "pill pill-warn", "Fix first": "pill" } as const;

type Props = { url: string; originalityUrl: string; version?: string; productId?: string };

/** The "Ready to post?" checks beside the download buttons: what is missing and where to fix it. Never a block. */
export function PreflightCard({ url, originalityUrl, version, productId }: Props) {
  // Shares the originality note's request: the check reads the fingerprint that request stores
  const originality = useQuery({
    queryKey: ["originality", originalityUrl, version],
    queryFn: ({ signal }) => getJson<Originality>(originalityUrl, signal),
    retry: false,
  });
  const check = useQuery({
    queryKey: ["preflight", url, version, originality.status],
    queryFn: ({ signal }) => getJson<Preflight>(url, signal),
    enabled: !originality.isPending,
    retry: false,
  });
  if (check.isPending) return <p className="muted small">Checking that it is ready to post…</p>;
  if (check.isError) return <p className="muted small">The pre-flight check could not run; you can still download.</p>;
  const { verdict, counts, checks } = check.data;
  const open = checks.filter((item) => item.status !== "pass");
  return (
    <div className="stack" aria-label="Ready to post?">
      <div className="row">
        <strong>Ready to post?</strong>
        <span className={PILL[verdict]} style={verdict === "Fix first" ? { background: "var(--danger-soft)", color: "var(--danger)" } : undefined}>{verdict}</span>
        <span className="muted small">{`${counts.pass} passed, ${counts.warn} to look at, ${counts.fail} to fix`}</span>
      </div>
      {open.length > 0 && (
        <ul className="small">
          {open.map((item) => (
            <li key={item.id}>
              <strong>{`${MARK[item.status]} ${item.label}`}</strong>
              {item.reason && `: ${item.reason}`}
              {item.fix_where && (
                <>
                  {". "}
                  {item.fix_step && productId ? <Link className="link" to={`/studio/${productId}?step=${item.fix_step}`}>{item.fix_where}</Link> : item.fix_where}
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      <details>
        <summary className="muted small">All checks</summary>
        <ul className="small">{checks.map((item) => <li key={item.id}>{`${MARK[item.status]} ${item.label}`}</li>)}</ul>
      </details>
    </div>
  );
}
