import { FlaskConical, Plus, Trash2, X } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Empty, ErrorNote, PageHead, Skeleton } from "../components/ui";
import { useExperimentActions, useExperiments } from "../hooks/useExperiments";
import { useLedger } from "../hooks/useResults";
import { useBriefs } from "../hooks/useStudio";
import type { Experiment, Template, Variant, Verdict } from "../types/experiments";
import type { Platform, Post } from "../types/results";

const PLATFORMS: [Platform, string][] = [["tiktok", "TikTok"], ["facebook", "Facebook"], ["instagram", "Instagram"], ["youtube", "YouTube"]];
const VERDICT_PILL: Record<Verdict["status"], [string, string]> = {
  too_few_data: ["pill-warn", "Too few data"],
  no_clear_winner: ["pill-quiet", "No clear winner"],
  winner: ["pill-ok", "Winner"],
};
/** a project id is the product id plus "-v" and a suffix */
const productOf = (projectId: string) => projectId.split("-v")[0];

export function ExperimentsPage() {
  const experiments = useExperiments();
  const actions = useExperimentActions();
  const ledger = useLedger();
  if (experiments.isLoading) return <div className="page"><Skeleton /></div>;
  if (experiments.error || !experiments.data) return <div className="page"><ErrorNote error={experiments.error ?? new Error("No data")} /></div>;
  const { templates, rules } = experiments.data;
  return (
    <div className="page">
      <PageHead
        title="Experiments"
        text="Compare 2 to 4 versions of ONE thing for one product, post them on different days, and see which did better against your own usual views."
      />
      <div className="notice">
        <div>
          {`Change only the one thing you test. Never post the same video twice. Post a version every ${rules.spacing_days} days or so, and record the numbers about ${rules.checkpoints.join(", ")} after each post. The verdict needs at least ${rules.min_measured} posts per version, measured a day or more after posting; a winner must reach ${rules.win_margin}× the next version, or the difference is treated as noise. Even then it is a hint from a few posts, not a proof.`}
        </div>
      </div>
      <ErrorNote error={actions.create.error ?? actions.remove.error ?? actions.link.error ?? actions.unlink.error} />
      <NewExperiment templates={templates} create={actions.create} />
      {experiments.data.experiments.length ? (
        <section className="stack">
          <h2>Your experiments</h2>
          {experiments.data.experiments.map((experiment) => (
            <ExperimentCard
              key={experiment.experiment_id}
              experiment={experiment}
              templates={templates}
              posts={ledger.data?.posts ?? []}
              busy={actions.link.isPending || actions.unlink.isPending || actions.remove.isPending}
              onLink={(variantId, postId) => actions.link.mutate({ id: experiment.experiment_id, variantId, postId })}
              onUnlink={(postId) => actions.unlink.mutate({ id: experiment.experiment_id, postId })}
              onRemove={() => {
                if (window.confirm("Remove this experiment? Its posts stay in the ledger.")) actions.remove.mutate(experiment.experiment_id);
              }}
            />
          ))}
        </section>
      ) : (
        <Empty icon={<FlaskConical size={32} aria-hidden="true" />} title="No experiments yet" text="Pick what to test above, then post each version and link its post here." />
      )}
    </div>
  );
}

function NewExperiment({ templates, create }: { templates: Template[]; create: ReturnType<typeof useExperimentActions>["create"] }) {
  const briefs = useBriefs();
  const [attribute, setAttribute] = useState(templates[0].attribute);
  const template = templates.find((t) => t.attribute === attribute) ?? templates[0];
  const [form, setForm] = useState({ product_id: "", platform: "tiktok" as Platform, starts_on: "", hypothesis: template.hypothesis });
  const [variants, setVariants] = useState<{ label: string; output: string }[]>([{ label: "", output: "" }, { label: "", output: "" }]);
  const products = [...new Map((briefs.data ?? []).map((record) => [productOf(record.product_id), record.brief.title || productOf(record.product_id)])).entries()];

  const choose = (next: string) => {
    const picked = templates.find((t) => t.attribute === next) ?? templates[0];
    setAttribute(picked.attribute);
    setForm({ ...form, hypothesis: picked.hypothesis });
    setVariants([0, 1].map((index) => ({ label: picked.labels[index]?.value ?? "", output: "" })));
  };
  const setVariant = (index: number, field: "label" | "output", value: string) =>
    setVariants(variants.map((variant, i) => (i === index ? { ...variant, [field]: value } : variant)));
  const submit = (event: FormEvent) => {
    event.preventDefault();
    create.mutate(
      { ...form, attribute, starts_on: form.starts_on || undefined, variants },
      { onSuccess: () => choose(attribute) },
    );
  };
  return (
    <form className="card stack" style={{ padding: 18 }} onSubmit={submit}>
      <h2>Plan an experiment</h2>
      <div className="row" style={{ alignItems: "flex-end" }}>
        <label className="field">What to test
          <select className="input" value={attribute} onChange={(event) => choose(event.target.value)}>
            {templates.map((t) => <option key={t.attribute} value={t.attribute}>{t.title}</option>)}
          </select>
        </label>
        <label className="field">Product
          <select className="input" required value={form.product_id} onChange={(event) => setForm({ ...form, product_id: event.target.value })}>
            <option value="">Choose…</option>
            {products.map(([id, title]) => <option key={id} value={id}>{`${title} (${id})`}</option>)}
          </select>
        </label>
        <label className="field">Platform
          <select className="input" value={form.platform} onChange={(event) => setForm({ ...form, platform: event.target.value as Platform })}>
            {PLATFORMS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <label className="field">First post on
          <input className="input" type="date" value={form.starts_on} onChange={(event) => setForm({ ...form, starts_on: event.target.value })} />
        </label>
      </div>
      <label className="field">Hypothesis
        <textarea className="input" rows={2} required maxLength={500} value={form.hypothesis} onChange={(event) => setForm({ ...form, hypothesis: event.target.value })} />
      </label>
      <p className="small muted">{`Versions: ${template.outputs}. Leave "Output" empty while a version is still to make. Name an output in plain words, such as "the first hook variant", "silent" or "cover B".`}</p>
      {variants.map((variant, index) => (
        <div className="row" key={index} style={{ alignItems: "flex-end" }}>
          {template.labels.length ? (
            <label className="field">{`Version ${index + 1}`}
              <select className="input" required value={variant.label} onChange={(event) => setVariant(index, "label", event.target.value)}>
                <option value="">Choose…</option>
                {template.labels.map((l) => <option key={l.value} value={l.value}>{l.name}</option>)}
              </select>
            </label>
          ) : (
            <label className="field">{`Version ${index + 1}`}
              <input className="input" required maxLength={80} value={variant.label} onChange={(event) => setVariant(index, "label", event.target.value)} />
            </label>
          )}
          <label className="field">Output
            <input className="input" maxLength={80} placeholder="first hook variant, silent, cover B…" value={variant.output} onChange={(event) => setVariant(index, "output", event.target.value)} />
          </label>
          {variants.length > template.min_variants && (
            <button type="button" className="icon-button" aria-label="Remove this version" onClick={() => setVariants(variants.filter((_, i) => i !== index))}><X size={14} /></button>
          )}
        </div>
      ))}
      <div className="row">
        {variants.length < template.max_variants && (
          <button type="button" className="btn btn-sm" onClick={() => setVariants([...variants, { label: "", output: "" }])}><Plus size={14} aria-hidden="true" />Add a version</button>
        )}
        <button className="btn btn-primary" type="submit" disabled={create.isPending}>Create experiment</button>
      </div>
    </form>
  );
}

function ExperimentCard({ experiment, templates, posts, busy, onLink, onUnlink, onRemove }: {
  experiment: Experiment;
  templates: Template[];
  posts: Post[];
  busy: boolean;
  onLink: (variantId: string, postId: string) => void;
  onUnlink: (postId: string) => void;
  onRemove: () => void;
}) {
  const { verdict } = experiment;
  const [pill, pillText] = VERDICT_PILL[verdict.status];
  const title = templates.find((t) => t.attribute === experiment.attribute)?.title ?? experiment.attribute;
  const linked = new Set(experiment.variants.flatMap((variant) => variant.posts.map((post) => post.post_id)));
  const candidates = posts.filter((post) => post.platform === experiment.platform && post.source_kind !== "dub" && productOf(post.source_id) === experiment.product_id && !linked.has(post.post_id));
  const nameOf = (label: string) => templates.find((t) => t.attribute === experiment.attribute)?.labels.find((l) => l.value === label)?.name ?? label;
  const stats = Object.fromEntries(verdict.variants.map((row) => [row.label, row]));
  return (
    <article className="card stack" style={{ padding: 16, gap: 10 }}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <strong>{`${title} · product ${experiment.product_id} · ${experiment.platform}`}</strong>
        <span className={`pill ${pill}`}>{pillText}</span>
      </div>
      <p className="small">{experiment.hypothesis}</p>
      <div className={`notice${verdict.status === "winner" ? "" : " notice-warn"}`}><div>{verdict.message}</div></div>
      {verdict.thin_baseline && <p className="small muted">Your usual views are built from fewer than 5 posts, so the ratios are a rough hint.</p>}
      <table className="table small">
        <thead><tr><th>Version</th><th>Output</th><th>Post on</th><th>Posts</th><th>Median ×</th></tr></thead>
        <tbody>
          {experiment.variants.map((variant) => (
            <tr key={variant.variant_id}>
              <td>{nameOf(variant.label)}{verdict.winner === variant.label && <span className="pill pill-ok" style={{ marginLeft: 8 }}>winner</span>}</td>
              <td>{variant.output || "to make"}</td>
              <td>{variant.planned_on ? new Date(variant.planned_on).toLocaleDateString() : "–"}</td>
              <td>{`${stats[variant.label]?.measured ?? 0} measured of ${variant.posts.length}`}</td>
              <td>{stats[variant.label]?.median_ratio ?? "–"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {experiment.variants.map((variant) => (
        <VariantPosts key={variant.variant_id} variant={variant} nameOf={nameOf} candidates={candidates} busy={busy} onLink={onLink} onUnlink={onUnlink} />
      ))}
      <div className="row">
        <button className="icon-button" aria-label="Remove experiment" title="Remove experiment" disabled={busy} onClick={onRemove}><Trash2 size={16} /></button>
      </div>
    </article>
  );
}

function VariantPosts({ variant, nameOf, candidates, busy, onLink, onUnlink }: {
  variant: Variant;
  nameOf: (label: string) => string;
  candidates: Post[];
  busy: boolean;
  onLink: ExperimentCardProps["onLink"];
  onUnlink: ExperimentCardProps["onUnlink"];
}) {
  const [postId, setPostId] = useState("");
  return (
    <div className="stack" style={{ gap: 6 }}>
      <strong className="small">{nameOf(variant.label)}</strong>
      {variant.posts.map((post) => (
        <div key={post.post_id} className="row small">
          <a href={post.post_url} target="_blank" rel="noopener noreferrer">{`${post.source_label}${post.variant_id ? ` ${post.variant_id}` : ""}`}</a>
          <span className="muted">{`${post.age_days} days ago`}</span>
          <span className={`pill ${post.ratio === null ? "pill-quiet" : post.ratio >= 1 ? "pill-ok" : "pill-quiet"}`}>{post.ratio === null ? "No 24 h numbers yet" : `${post.ratio}× usual`}</span>
          {post.checkpoints.map((mark) => (
            <span key={mark.mark} className={`pill ${mark.done ? "pill-ok" : mark.overdue ? "pill-warn" : "pill-quiet"}`} title={`Due ${new Date(mark.due_at).toLocaleString()}`}>{`${mark.mark}${mark.done ? " ✓" : mark.overdue ? " due" : ""}`}</span>
          ))}
          <button className="icon-button" aria-label="Unlink this post" title="Unlink this post" disabled={busy} onClick={() => onUnlink(post.post_id)}><X size={14} /></button>
        </div>
      ))}
      <div className="row">
        <select className="input" style={{ width: "auto" }} aria-label={`Post to link to ${nameOf(variant.label)}`} value={postId} onChange={(event) => setPostId(event.target.value)}>
          <option value="">Link a post…</option>
          {candidates.map((post) => <option key={post.post_id} value={post.post_id}>{`${post.source_label}${post.variant_id ? ` ${post.variant_id}` : ""} · ${new Date(post.posted_at).toLocaleDateString()}`}</option>)}
        </select>
        <button className="btn btn-sm" disabled={busy || !postId} onClick={() => { onLink(variant.variant_id, postId); setPostId(""); }}>Link</button>
      </div>
    </div>
  );
}

type ExperimentCardProps = Parameters<typeof ExperimentCard>[0];
