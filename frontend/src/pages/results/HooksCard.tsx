import { useState } from "react";
import { useHooks } from "../../hooks/useResults";
import { HOOK_TYPES, VIDEO_FORMATS } from "../../lib/studio";
import type { HookEntry } from "../../types/results";

function details(hook: HookEntry) {
  return [hook.hook_type && HOOK_TYPES[hook.hook_type], hook.format && VIDEO_FORMATS[hook.format].label, hook.product_title]
    .filter(Boolean)
    .join(" · ");
}

function HookRow({ hook }: { hook: HookEntry }) {
  const [copied, setCopied] = useState(false);
  const copy = () => void navigator.clipboard.writeText(hook.text).then(() => setCopied(true));
  return (
    <li className="row" style={{ justifyContent: "space-between" }}>
      <div>
        <div>{hook.text}</div>
        <div className="small muted">{`${hook.ratio}× your usual views${details(hook) ? ` · ${details(hook)}` : ""}`}</div>
      </div>
      <button className="btn btn-sm" onClick={copy}>{copied ? "Copied" : "Copy"}</button>
    </li>
  );
}

/** Opening lines of posts that beat the account's usual views, to reuse as ideas, and weak ones to skip. */
export function HooksCard() {
  const hooks = useHooks();
  const data = hooks.data;
  if (!data || (!data.wins.length && !data.avoid.length)) return null;
  return (
    <section className="card stack" style={{ padding: 18 }}>
      <h2>Winning hooks</h2>
      <p className="small muted">{`Hooks of posts with at least ${data.rules.win_ratio}× your usual views. New briefs get only the hook type and video format of the best three, never the text. Past results are a hint, not proof.`}</p>
      <ul className="stack" style={{ listStyle: "none", padding: 0 }}>{data.wins.map((hook) => <HookRow key={hook.text} hook={hook} />)}</ul>
      {data.avoid.length > 0 && (
        <details>
          <summary className="small">{`Hooks to avoid (under ${data.rules.low_ratio}× your usual views)`}</summary>
          <ul className="stack" style={{ listStyle: "none", padding: 0, marginTop: 10 }}>{data.avoid.map((hook) => <HookRow key={hook.text} hook={hook} />)}</ul>
        </details>
      )}
    </section>
  );
}
