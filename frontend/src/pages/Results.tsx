import { useQuery } from "@tanstack/react-query";
import { BarChart3, Download, Plus, Sparkles, Trash2, Upload } from "lucide-react";
import { useState, type ChangeEvent, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Empty, ErrorNote, PageHead, Skeleton } from "../components/ui";
import { DUB_API } from "../hooks/useDub";
import { LIVE_API } from "../hooks/useLive";
import { RESULTS_API, useAccountActions, useLearnFromResults, useLedger, useResultActions } from "../hooks/useResults";
import { API, useBriefs } from "../hooks/useStudio";
import { money } from "../lib/money";
import { HOOK_TYPES, platformName, VIDEO_FORMATS } from "../lib/studio";
import { getJson } from "../services/http";
import { pilotApi } from "../services/pilotApi";
import type { DubRecord } from "../types/dub";
import type { LiveRecord } from "../types/live";
import type { HookType, VideoFormat } from "../types/studio";
import type { Account, ImportReport, Ledger, Metrics, Platform, Post, SourceKind } from "../types/results";
import { CommentsPanel } from "./results/CommentsPanel";
import { CostCard } from "./results/CostCard";
import { HooksCard } from "./results/HooksCard";

const KINDS: [SourceKind, string][] = [["video", "Product video"], ["hook", "Hook variant"], ["carousel", "Photo post"], ["reply", "Reply video"], ["silent", "Silent version"], ["dub", "Dubbed video"], ["live", "LIVE clip"]];
const PLATFORMS: [Platform, string][] = [["tiktok", "TikTok"], ["facebook", "Facebook"], ["instagram", "Instagram"], ["youtube", "YouTube"]];
const METRICS: [keyof Metrics, string][] = [
  ["views", "Views"], ["likes", "Likes"], ["comments", "Comments"], ["shares", "Shares"], ["saves", "Saves"],
  ["avg_watch_seconds", "Avg watch (s)"], ["completion_rate", "Watched to end %"], ["search_share", "From search %"],
  ["for_you_share", "From For You %"], ["new_followers", "New followers"], ["orders", "Orders"], ["gmv", "GMV (đ)"],
];
const DANGER = { background: "var(--danger-soft)", color: "var(--danger)" };
const nowLocal = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16);
const toIso = (local: string) => new Date(local).toISOString();
const number = (value: number | null) => (value === null ? "–" : value.toLocaleString("en-US"));

const EMPTY_POST = { source_kind: "video" as SourceKind, source_id: "", variant_id: "", platform: "tiktok" as Platform, post_url: "", posted_at: nowLocal(), hook_text: "", selling_angle: "", music: "", search_keyword: "", duration_seconds: "", video_format: "", hook_type: "", account_id: "" };

export function ResultsPage() {
  const [filter, setFilter] = useState("");
  const ledger = useLedger(filter);
  const actions = useResultActions();
  if (ledger.isLoading) return <div className="page"><Skeleton /></div>;
  if (ledger.error || !ledger.data) return <div className="page"><ErrorNote error={ledger.error ?? new Error("No data")} /></div>;
  const { posts, baselines, rules, accounts } = ledger.data;
  const flagged = posts.filter((post) => post.flag);
  return (
    <div className="page">
      <PageHead
        title="Results"
        text="Where each video was posted and how it did. Each post is compared with your own usual result: the median views of your posts on the same account (on the same platform while it has no account), a day or more after posting."
      />
      <div className="notice">
        <div>
          {`Record the numbers about 1, 3 and 7 days after posting. A post ${rules.review_days} days old with less than ${rules.low_ratio}× your usual views, or whose daily views keep falling, gets the cheapest way to give it another chance. A group with fewer than ${rules.few_posts} posts is too small to trust.`}
        </div>
      </div>
      {Object.keys(baselines).length > 0 && (
        <div className="row">
          {Object.entries(baselines).map(([key, base]) => (
            <span key={key} className={`pill ${base.posts < rules.few_posts ? "pill-warn" : "pill-quiet"}`}>
              {`${base.label}: usual ${number(Math.round(base.median_views))} views (${base.posts} ${base.posts === 1 ? "post" : "posts"})`}
            </span>
          ))}
        </div>
      )}
      <ErrorNote error={actions.add.error ?? actions.remove.error ?? actions.measure.error ?? actions.forget.error} />
      <AccountsCard accounts={accounts} />
      <AddPost add={actions.add} accounts={accounts} />
      <ImportCsv run={actions.importCsv.mutate} busy={actions.importCsv.isPending} report={actions.importCsv.data} error={actions.importCsv.error} />

      {flagged.length > 0 && (
        <section className="stack">
          <h2>Needs a refresh</h2>
          {flagged.map((post) => (
            <div key={post.post_id} className="notice notice-warn">
              <div>
                <strong>{`${post.source_label} on ${post.account_label ?? post.platform}`}</strong>
                {` · ${post.flag?.reason === "low" ? `${post.ratio}× your usual views` : "daily views keep falling"}. ${post.flag?.advice}`}
              </div>
            </div>
          ))}
        </section>
      )}

      <CostCard />
      <HooksCard />
      <WhatWins wins={ledger.data.wins} thinBaseline={ledger.data.thin_baseline} />

      {accounts.length > 0 && (
        <label className="field" style={{ maxWidth: 280 }}>
          Show posts of
          <select className="input" value={filter} onChange={(event) => setFilter(event.target.value)}>
            <option value="">All accounts</option>
            <option value="unassigned">No account</option>
            {accounts.map((account) => <option key={account.account_id} value={account.account_id}>{`${account.label} (${platformName(account.platform)})`}</option>)}
          </select>
        </label>
      )}

      {posts.length ? (
        <section className="stack">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h2>Posts</h2>
            <a className="btn btn-sm" href={`${RESULTS_API}/export.csv${filter ? `?account=${encodeURIComponent(filter)}` : ""}`} download><Download size={14} aria-hidden="true" />Download CSV</a>
          </div>
          {posts.map((post) => (
            <PostCard
              key={post.post_id}
              post={post}
              busy={actions.measure.isPending || actions.forget.isPending || actions.remove.isPending}
              onMeasure={(metrics) => actions.measure.mutate({ postId: post.post_id, metrics })}
              onForget={(snapshotId) => actions.forget.mutate(snapshotId)}
              onRemove={() => {
                if (window.confirm("Remove this post and all its numbers from the ledger?")) actions.remove.mutate(post.post_id);
              }}
            />
          ))}
        </section>
      ) : (
        <Empty icon={<BarChart3 size={32} aria-hidden="true" />} title="No posts yet" text="Add a post when you publish a video, then record its numbers after a day." />
      )}
    </div>
  );
}

function AccountsCard({ accounts }: { accounts: Account[] }) {
  const actions = useAccountActions();
  const [form, setForm] = useState({ label: "", platform: "tiktok" as Platform, niche: "" });
  const [editing, setEditing] = useState<{ id: string; label: string; niche: string } | null>(null);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    actions.add.mutate({ ...form, label: form.label.trim() }, { onSuccess: () => setForm({ ...form, label: "", niche: "" }) });
  };
  const save = (event: FormEvent) => {
    event.preventDefault();
    if (editing) actions.change.mutate({ ...editing, label: editing.label.trim() }, { onSuccess: () => setEditing(null) });
  };
  return (
    <details className="card" style={{ padding: 18 }} open={accounts.length === 0}>
      <summary><strong>{`Accounts (${accounts.length})`}</strong></summary>
      <div className="stack" style={{ marginTop: 12 }}>
        <p className="small muted">An account is a profile you post from, such as @shop_a on TikTok. Each account gets its own usual views and its own 2-5 posts a week. Posts without an account are grouped by platform. Removing an account keeps its posts, now without an account. Post each video on one account only: the same video on two accounts is penalised.</p>
        <ErrorNote error={actions.add.error ?? actions.change.error ?? actions.remove.error} />
        {accounts.map((account) => (
          <div key={account.account_id} className="row" style={{ justifyContent: "space-between" }}>
            {editing?.id === account.account_id ? (
              <form className="row" style={{ alignItems: "flex-end" }} onSubmit={save}>
                <label className="field">Label<input className="input" required maxLength={60} value={editing.label} onChange={(event) => setEditing({ ...editing, label: event.target.value })} /></label>
                <label className="field" style={{ flex: "2 1 220px" }}>Note<input className="input" maxLength={200} value={editing.niche} onChange={(event) => setEditing({ ...editing, niche: event.target.value })} /></label>
                <button className="btn btn-sm btn-primary" type="submit" disabled={actions.change.isPending || !editing.label.trim()}>Save</button>
                <button className="btn btn-sm" type="button" onClick={() => setEditing(null)}>Cancel</button>
              </form>
            ) : (
              <>
                <span><strong>{account.label}</strong>{` · ${platformName(account.platform)}${account.niche ? ` · ${account.niche}` : ""}`}</span>
                <span className="row">
                  <button className="btn btn-sm" onClick={() => setEditing({ id: account.account_id, label: account.label, niche: account.niche })}>Edit</button>
                  <button
                    className="icon-button"
                    aria-label={`Remove ${account.label}`}
                    title="Remove account"
                    disabled={actions.remove.isPending}
                    onClick={() => {
                      if (window.confirm(`Remove ${account.label}? Its posts stay, without an account.`)) actions.remove.mutate(account.account_id);
                    }}
                  ><Trash2 size={16} /></button>
                </span>
              </>
            )}
          </div>
        ))}
        <form className="row" style={{ alignItems: "flex-end" }} onSubmit={submit}>
          <label className="field">Label<input className="input" required maxLength={60} placeholder="@shop_a" value={form.label} onChange={(event) => setForm({ ...form, label: event.target.value })} /></label>
          <label className="field">
            Platform
            <select className="input" value={form.platform} onChange={(event) => setForm({ ...form, platform: event.target.value as Platform })}>
              {PLATFORMS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
          <label className="field" style={{ flex: "2 1 220px" }}>Note (what it posts about)<input className="input" maxLength={200} value={form.niche} onChange={(event) => setForm({ ...form, niche: event.target.value })} /></label>
          <button className="btn" type="submit" disabled={actions.add.isPending || !form.label.trim()}><Plus size={16} aria-hidden="true" />Add account</button>
        </form>
      </div>
    </details>
  );
}

function AddPost({ add, accounts }: { add: ReturnType<typeof useResultActions>["add"]; accounts: Account[] }) {
  const [form, setForm] = useState(EMPTY_POST);
  const set = (field: keyof typeof EMPTY_POST) => (event: { target: { value: string } }) => setForm({ ...form, [field]: event.target.value });
  const briefs = useBriefs();
  const dubs = useQuery({ queryKey: ["dubs"], queryFn: ({ signal }) => getJson<DubRecord[]>(DUB_API, signal), enabled: form.source_kind === "dub" });
  const lives = useQuery({ queryKey: ["lives"], queryFn: ({ signal }) => getJson<LiveRecord[]>(LIVE_API, signal), enabled: form.source_kind === "live" });
  const variantPath = form.source_kind === "hook" ? "hooks" : form.source_kind === "reply" ? "replies" : null;
  const variants = useQuery({
    queryKey: ["result-variants", form.source_id, variantPath],
    queryFn: ({ signal }) => getJson<{ id: string; text?: string; comment?: string }[]>(`${API}/${form.source_id}/${variantPath}`, signal),
    enabled: Boolean(variantPath && form.source_id),
  });
  const liveClips = lives.data?.find((live) => live.live_id === form.source_id)?.clips ?? [];
  const sources = form.source_kind === "dub"
    ? (dubs.data ?? []).map((dub) => [dub.dub_id, dub.title || dub.dub_id])
    : form.source_kind === "live"
    ? (lives.data ?? []).map((live) => [live.live_id, live.title || live.live_id])
    : (briefs.data ?? []).map((record) => [record.product_id, `${record.brief.title || record.product_id} (${record.product_id})`]);
  // what the server fills in when the field is left empty
  const brief = form.source_kind === "dub" || form.source_kind === "live" ? undefined : briefs.data?.find((record) => record.product_id === form.source_id)?.brief;
  const briefFormat = brief?.format && form.source_kind !== "carousel" ? VIDEO_FORMATS[brief.format].label : "";
  const briefHook = brief?.hook_type && form.source_kind === "video" ? HOOK_TYPES[brief.hook_type] : "";

  const submit = (event: FormEvent) => {
    event.preventDefault();
    add.mutate(
      {
        source_kind: form.source_kind,
        source_id: form.source_id,
        ...((variantPath || form.source_kind === "live") && { variant_id: form.variant_id }),
        platform: form.platform,
        ...(form.account_id && { account_id: form.account_id }),
        post_url: form.post_url.trim(),
        posted_at: toIso(form.posted_at),
        ...(form.hook_text.trim() && { hook_text: form.hook_text.trim() }),
        ...(form.selling_angle.trim() && { selling_angle: form.selling_angle.trim() }),
        ...(form.music && { music: form.music === "yes" }),
        ...(form.search_keyword.trim() && { search_keyword: form.search_keyword.trim() }),
        ...(form.duration_seconds && { duration_seconds: Number(form.duration_seconds) }),
        ...(form.video_format && { video_format: form.video_format as VideoFormat }),
        ...(form.hook_type && { hook_type: form.hook_type as HookType }),
      },
      { onSuccess: () => setForm({ ...EMPTY_POST, posted_at: nowLocal() }) },
    );
  };

  return (
    <form className="card stack" style={{ padding: 18 }} onSubmit={submit}>
      <strong>Add a post</strong>
      <div className="row" style={{ alignItems: "flex-end" }}>
        <label className="field">
          What was posted
          <select className="input" value={form.source_kind} onChange={(event) => setForm({ ...form, source_kind: event.target.value as SourceKind, source_id: "", variant_id: "" })}>
            {KINDS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <label className="field" style={{ flex: "2 1 260px" }}>
          {form.source_kind === "dub" ? "Dub" : form.source_kind === "live" ? "LIVE recording" : "Video (studio project)"}
          <select className="input" required value={form.source_id} onChange={(event) => setForm({ ...form, source_id: event.target.value, variant_id: "" })}>
            <option value="">Choose</option>
            {sources.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </select>
        </label>
        {form.source_kind === "live" && (
          <label className="field" style={{ flex: "1 1 220px" }}>
            Clip
            <select className="input" required value={form.variant_id} onChange={set("variant_id")}>
              <option value="">Choose</option>
              {liveClips.map((clip) => <option key={clip.n} value={`clip_${clip.n}`}>{`Clip ${clip.n}: ${clip.title || "no product"}`.slice(0, 80)}</option>)}
            </select>
          </label>
        )}
        {variantPath && (
          <label className="field" style={{ flex: "1 1 220px" }}>
            {form.source_kind === "hook" ? "Hook" : "Reply"}
            <select className="input" required value={form.variant_id} onChange={set("variant_id")}>
              <option value="">Choose</option>
              {(variants.data ?? []).map((item) => <option key={item.id} value={item.id}>{`${item.id}: ${item.text ?? item.comment ?? ""}`.slice(0, 80)}</option>)}
            </select>
          </label>
        )}
      </div>
      <div className="row" style={{ alignItems: "flex-end" }}>
        <label className="field">
          Platform
          <select className="input" value={form.platform} onChange={(event) => setForm({ ...form, platform: event.target.value as Platform, account_id: "" })}>
            {PLATFORMS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <label className="field">
          Account
          <select className="input" value={form.account_id} onChange={set("account_id")}>
            <option value="">No account</option>
            {accounts.filter((account) => account.platform === form.platform).map((account) => <option key={account.account_id} value={account.account_id}>{account.label}</option>)}
          </select>
        </label>
        <label className="field" style={{ flex: "2 1 280px" }}>Post link<input className="input" type="url" required placeholder="https://www.tiktok.com/@you/video/..." value={form.post_url} onChange={set("post_url")} /></label>
        <label className="field">Posted at<input className="input" type="datetime-local" required value={form.posted_at} onChange={set("posted_at")} /></label>
      </div>
      <div className="row" style={{ alignItems: "flex-end" }}>
        <label className="field" style={{ flex: "2 1 220px" }} title="Empty for a hook variant: taken from the studio">Hook (opening line)<input className="input" type="text" maxLength={300} value={form.hook_text} onChange={set("hook_text")} /></label>
        <label className="field" style={{ flex: "2 1 220px" }} title="Empty: taken from the video's script">Selling angle<input className="input" type="text" maxLength={300} value={form.selling_angle} onChange={set("selling_angle")} /></label>
        <label className="field">
          Music
          <select className="input" value={form.music} onChange={set("music")}>
            <option value="">Not noted</option>
            <option value="yes">With music</option>
            <option value="no">No music</option>
          </select>
        </label>
        <label className="field" style={{ flex: "1 1 160px" }}>Search keyword<input className="input" type="text" maxLength={100} value={form.search_keyword} onChange={set("search_keyword")} /></label>
        <label className="field" style={{ width: 110 }}>Length (s)<input className="input" type="number" min={1} max={3600} value={form.duration_seconds} onChange={set("duration_seconds")} /></label>
        <label className="field">
          Video format
          <select className="input" value={form.video_format} onChange={set("video_format")}>
            <option value="">{briefFormat ? `From the script: ${briefFormat}` : "Not noted"}</option>
            {Object.entries(VIDEO_FORMATS).map(([value, { label }]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <label className="field">
          Hook type
          <select className="input" value={form.hook_type} onChange={set("hook_type")}>
            <option value="">{briefHook ? `From the script: ${briefHook}` : "Not noted"}</option>
            {Object.entries(HOOK_TYPES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <button className="btn btn-primary" type="submit" disabled={add.isPending || !form.source_id || (Boolean(variantPath) && !form.variant_id)}><Plus size={16} aria-hidden="true" />Add post</button>
      </div>
    </form>
  );
}

function ImportCsv({ run, busy, report, error }: { run: (csv: string) => void; busy: boolean; report?: ImportReport; error: unknown }) {
  const [text, setText] = useState("");
  const load = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (file) void file.text().then(setText);
  };
  return (
    <details className="card" style={{ padding: 18 }}>
      <summary><strong>Import a TikTok Studio export (CSV)</strong></summary>
      <div className="stack" style={{ marginTop: 12 }}>
        <p className="small muted">Rows are matched to posts of the ledger by the video link or id. Add the posts first; other rows are listed, not added. The numbers are saved as measured now.</p>
        <div className="row">
          <input type="file" accept=".csv,text/csv" onChange={load} />
        </div>
        <textarea className="input" rows={5} placeholder="…or paste the CSV here" value={text} onChange={(event) => setText(event.target.value)} />
        <div className="row">
          <button className="btn" disabled={busy || !text.trim()} onClick={() => run(text)}><Upload size={16} aria-hidden="true" />Import</button>
        </div>
        <ErrorNote error={error} />
        {report && (
          <div className="small stack" style={{ gap: 6 }}>
            <span>{`${report.imported} of ${report.rows} rows saved.`}</span>
            {!report.has_post_column && <span style={DANGER} className="pill">No column with the video link or id was found, so no row can be matched to a post.</span>}
            <span>{`Columns read: ${Object.entries(report.matched_columns).map(([header, name]) => `${header} → ${name}`).join(", ") || "none"}`}</span>
            {report.ignored_columns.length > 0 && <span className="muted">{`Ignored: ${report.ignored_columns.join(", ")}`}</span>}
            {report.unmatched.slice(0, 20).map((row) => <span key={`${row.line}-${row.post}`} className="muted">{`Line ${row.line}: ${row.post ?? "no link"} (${row.reason})`}</span>)}
          </div>
        )}
      </div>
    </details>
  );
}

function WhatWins({ wins, thinBaseline }: { wins: Ledger["wins"]; thinBaseline: boolean }) {
  const learn = useLearnFromResults();
  const rules = useQuery({ queryKey: ["creative-knowledge"], queryFn: ({ signal }) => pilotApi.creativeKnowledge(undefined, signal) });
  const waiting = (rules.data?.items ?? []).filter((item) => item.status === "proposed" && item.source_refs.some((ref) => ref.startsWith("results:"))).length;
  const shown = wins.filter((group) => group.rows.length);
  if (!shown.length) return null;
  const report = learn.data;
  return (
    <section className="card stack" style={{ padding: 18 }}>
      <h2>What wins on your account</h2>
      <p className="small muted">Median of each post's views divided by your usual views: above 1 beats your usual result. Groups marked "few" have too few posts to trust yet.</p>
      {thinBaseline && <p className="small muted">Your usual views are built from fewer than 5 posts, so these numbers are a rough hint.</p>}
      <div className="row">
        <button className="btn btn-sm" disabled={learn.isPending} onClick={() => learn.mutate()}><Sparkles size={14} aria-hidden="true" />Learn from results</button>
        <span className="small muted">
          {report && report.created + report.refreshed + report.decided === 0
            ? "No clear pattern yet: a pattern needs 5 posts of at least 2 products and a clear gap. "
            : report ? `${report.created} new, ${report.refreshed} updated. ` : ""}
          {waiting > 0
            ? <>{`${waiting} proposed ${waiting === 1 ? "rule waits" : "rules wait"} for your OK in `}<Link to="/memory">AI memory</Link>. They are patterns in past posts, not proof.</>
            : "Proposed rules wait for your OK in AI memory; nothing is used before you approve it."}
        </span>
      </div>
      <ErrorNote error={learn.error} />
      <table className="table">
        <thead><tr><th>Attribute</th><th>Value</th><th>Posts</th><th>Median ×</th><th>Median cost per 1,000 views</th></tr></thead>
        <tbody>
          {shown.flatMap((group) => group.rows.map((row, index) => (
            <tr key={`${group.attribute}-${row.value}`}>
              <td>{index === 0 ? group.label : ""}</td>
              <td>{group.attribute === "platform" ? platformName(row.value) : row.value}</td>
              <td>{row.posts}{row.few && <span className="pill pill-warn" style={{ marginLeft: 8 }}>few</span>}</td>
              <td>{row.median_ratio}</td>
              <td>{money(row.median_cost_per_1k_views)}</td>
            </tr>
          )))}
        </tbody>
      </table>
    </section>
  );
}

function costLine({ cost }: Post) {
  if (cost.vnd === null) return "Cost unknown";
  const parts = [`Cost ${cost.status === "partial" ? "at least " : ""}${money(cost.vnd)}${cost.shared_by > 1 ? ` (shared by ${cost.shared_by} posts)` : ""}`];
  if (cost.per_1k_views !== null) parts.push(`${money(cost.per_1k_views)} per 1,000 views${cost.measured_early ? " (measured under 24 h)" : ""}`);
  if (cost.per_order !== null) parts.push(`${money(cost.per_order)} per order`);
  if (cost.gmv_minus_cost !== null) parts.push(`GMV minus cost ${money(cost.gmv_minus_cost)}`);
  return parts.join(" · ");
}

function PostCard({ post, busy, onMeasure, onForget, onRemove }: {
  post: Post;
  busy: boolean;
  onMeasure: (metrics: Partial<Metrics> & { captured_at?: string }) => void;
  onForget: (snapshotId: string) => void;
  onRemove: () => void;
}) {
  const [values, setValues] = useState<Record<string, string>>({ captured_at: nowLocal() });
  const ratioPill = post.ratio === null
    ? <span className="pill pill-quiet">No 24 h numbers yet</span>
    : <span className={`pill ${post.ratio >= 1 ? "pill-ok" : post.flag ? "pill-warn" : "pill-quiet"}`}>{`${post.ratio}× usual`}</span>;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const metrics = Object.fromEntries(METRICS.filter(([key]) => values[key]?.trim()).map(([key]) => [key, Number(values[key])]));
    onMeasure({ ...metrics, captured_at: toIso(values.captured_at) });
    setValues({ captured_at: nowLocal() });
  };
  return (
    <article className="card stack" style={{ padding: 16, gap: 10, ...(post.flag && { borderColor: "var(--warn)", borderWidth: 2 }) }}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <strong>{`${post.source_label}${post.variant_id ? ` ${post.variant_id}` : ""} · ${post.source_id}`}</strong>
        {ratioPill}
      </div>
      <div className="row small">
        <a href={post.post_url} target="_blank" rel="noopener noreferrer">{`${post.account_label ?? platformName(post.platform)} post`}</a>
        <span className="muted">{`Posted ${new Date(post.posted_at).toLocaleString()} · ${post.age_days} days ago`}</span>
        {post.hook_text && <span>{`Hook: ${post.hook_text}`}</span>}
        {post.selling_angle && <span className="muted">{`Angle: ${post.selling_angle}`}</span>}
        {post.music !== null && <span className="muted">{post.music ? "With music" : "No music"}</span>}
        {post.search_keyword && <span className="muted">{`Keyword: ${post.search_keyword}`}</span>}
        {post.video_format && <span className="muted">{`Format: ${VIDEO_FORMATS[post.video_format].label}`}</span>}
        {post.hook_type && <span className="muted">{`Hook type: ${HOOK_TYPES[post.hook_type]}`}</span>}
        <span className="muted">{costLine(post)}</span>
      </div>
      {post.snapshots.length > 0 && (
        <div style={{ overflowX: "auto" }}>
          <table className="table small">
            <thead><tr><th>Measured</th>{METRICS.map(([, label]) => <th key={label}>{label}</th>)}<th /></tr></thead>
            <tbody>
              {post.snapshots.map((snapshot) => (
                <tr key={snapshot.snapshot_id}>
                  <td title={snapshot.source}>{new Date(snapshot.captured_at).toLocaleString()}</td>
                  {METRICS.map(([key]) => <td key={key}>{number(snapshot[key])}</td>)}
                  <td><button className="icon-button" aria-label="Remove these numbers" title="Remove these numbers" disabled={busy} onClick={() => onForget(snapshot.snapshot_id)}><Trash2 size={14} /></button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <details>
        <summary className="small">Add numbers</summary>
        <form className="row" style={{ alignItems: "flex-end", marginTop: 10 }} onSubmit={submit}>
          <label className="field">Measured at<input className="input" type="datetime-local" required value={values.captured_at} onChange={(event) => setValues({ ...values, captured_at: event.target.value })} /></label>
          {METRICS.map(([key, label]) => (
            <label key={key} className="field" style={{ width: 120 }}>
              {label}
              <input className="input" type="number" min={0} step="any" value={values[key] ?? ""} onChange={(event) => setValues({ ...values, [key]: event.target.value })} />
            </label>
          ))}
          <button className="btn btn-sm" type="submit" disabled={busy || !METRICS.some(([key]) => values[key]?.trim())}>Save numbers</button>
        </form>
      </details>
      <CommentsPanel post={post} />
      <div className="row">
        <button className="icon-button" aria-label="Remove post" title="Remove post" disabled={busy} onClick={onRemove}><Trash2 size={16} /></button>
      </div>
    </article>
  );
}
