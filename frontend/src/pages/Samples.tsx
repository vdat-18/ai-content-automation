import { useMutation } from "@tanstack/react-query";
import { PackageCheck, Plus, Sparkles, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Empty, ErrorNote, PageHead, Skeleton } from "../components/ui";
import { useSampleActions, useSamples } from "../hooks/useSamples";
import { API, useProducts } from "../hooks/useStudio";
import { newProjectId } from "../lib/studio";
import { postJson } from "../services/http";
import type { Collaboration, Sample, SampleStatus } from "../types/samples";

const today = () => new Date().toLocaleDateString("en-CA");
const STATUSES: [SampleStatus, string][] = [["requested", "Requested"], ["received", "In hand"], ["posted", "Posted"], ["cancelled", "Cancelled"]];
const DANGER = { background: "var(--danger-soft)", color: "var(--danger)" };

const EMPTY_FORM = { product_id: "", requested_on: today(), received_on: "", post_by: "", collaboration: "open" as Collaboration, commission_rate: "", note: "" };

export function SamplesPage() {
  const samples = useSamples();
  const products = useProducts();
  const { add, change, remove } = useSampleActions();
  const [form, setForm] = useState(EMPTY_FORM);
  const set = (field: keyof typeof EMPTY_FORM) => (event: { target: { value: string } }) => setForm({ ...form, [field]: event.target.value });

  if (samples.isLoading) return <div className="page"><Skeleton /></div>;
  if (samples.error || !samples.data) return <div className="page"><ErrorNote error={samples.error ?? new Error("No data")} /></div>;
  const { items, default_post_days: days, due_soon_days: soon } = samples.data;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    add.mutate(
      {
        product_id: form.product_id,
        requested_on: form.requested_on,
        ...(form.received_on && { received_on: form.received_on }),
        ...(form.post_by && { post_by: form.post_by }),
        collaboration: form.collaboration,
        commission_rate: form.commission_rate ? Number(form.commission_rate) : null,
        note: form.note.trim(),
      },
      { onSuccess: () => setForm({ ...EMPTY_FORM, requested_on: today() }) },
    );
  };

  return (
    <div className="page">
      <PageHead
        title="Samples"
        text="Free samples you asked sellers for, and the day to post their video by. A sample in hand is your chance to film a real part of your own, and this list records that you used the product."
      />
      <div className="notice">
        <div>
          {`The deadline is ${days} days after the sample arrives unless you set another date. This comes from a TikTok Shop guide and is not confirmed for TikTok Shop Vietnam: use the date your seller or the affiliate center gives you. Samples are marked due ${soon} days before.`}
        </div>
      </div>
      <ErrorNote error={add.error ?? change.error ?? remove.error} />

      <form className="card stack" style={{ padding: 18 }} onSubmit={submit}>
        <strong>Add a sample</strong>
        <div className="row" style={{ alignItems: "flex-end" }}>
          <label className="field" style={{ flex: "2 1 260px" }}>
            Product
            <select className="input" required value={form.product_id} onChange={set("product_id")}>
              <option value="">Choose a collected product</option>
              {(products.data ?? []).map((product) => <option key={product.product_id} value={product.product_id}>{product.title ?? product.product_id}</option>)}
            </select>
          </label>
          <label className="field">Requested on<input className="input" type="date" required value={form.requested_on} onChange={set("requested_on")} /></label>
          <label className="field">Arrived on<input className="input" type="date" value={form.received_on} onChange={set("received_on")} /></label>
          <label className="field" title={`Empty: ${days} days after it arrived`}>Post by<input className="input" type="date" value={form.post_by} onChange={set("post_by")} /></label>
        </div>
        <div className="row" style={{ alignItems: "flex-end" }}>
          <label className="field">
            Collaboration
            <select className="input" value={form.collaboration} onChange={set("collaboration")}>
              <option value="open">Open</option>
              <option value="target">Target (its rate overrides the open one)</option>
            </select>
          </label>
          <label className="field" style={{ width: 130 }}>Commission %<input className="input" type="number" min={0} max={100} step={0.01} value={form.commission_rate} onChange={set("commission_rate")} /></label>
          <label className="field" style={{ flex: "1 1 220px" }}>Note<input className="input" type="text" maxLength={1000} value={form.note} onChange={set("note")} /></label>
          <button className="btn btn-primary" type="submit" disabled={add.isPending || !form.product_id}><Plus size={16} aria-hidden="true" />Add sample</button>
        </div>
      </form>

      {items.length ? (
        <div className="stack">
          {items.map((sample) => (
            <SampleCard
              key={sample.sample_id}
              sample={sample}
              busy={change.isPending || remove.isPending}
              onChange={(changes) => change.mutate({ sampleId: sample.sample_id, changes })}
              onRemove={() => {
                if (window.confirm("Remove this sample from the list?")) remove.mutate(sample.sample_id);
              }}
            />
          ))}
        </div>
      ) : (
        <Empty icon={<PackageCheck size={32} aria-hidden="true" />} title="No samples yet" text="Add a sample when you ask a seller for one, then mark the day it arrives." />
      )}
    </div>
  );
}

function DeadlinePill({ sample }: { sample: Sample }) {
  if (sample.status === "posted") return <span className="pill pill-ok">{`Posted ${sample.posted_on ?? ""}`}</span>;
  if (sample.status === "cancelled") return <span className="pill pill-quiet">Cancelled</span>;
  if (!sample.post_by || sample.days_left === null) return <span className="pill pill-quiet">Waiting for the sample</span>;
  if (sample.deadline === "overdue") return <span className="pill" style={DANGER}>{`Overdue by ${-sample.days_left} ${-sample.days_left === 1 ? "day" : "days"}`}</span>;
  const left = sample.days_left === 0 ? "Post today" : `${sample.days_left} ${sample.days_left === 1 ? "day" : "days"} left`;
  return <span className={`pill ${sample.deadline === "due_soon" ? "pill-warn" : "pill-quiet"}`}>{left}</span>;
}

function SampleCard({ sample, busy, onChange, onRemove }: {
  sample: Sample;
  busy: boolean;
  onChange: (changes: Partial<Sample>) => void;
  onRemove: () => void;
}) {
  const navigate = useNavigate();
  const start = useMutation({
    mutationFn: () => postJson(`${API}/${sample.product_id}/select`),
    onSuccess: () => navigate(`/studio/${newProjectId(sample.product_id)}`),
  });
  const latest = sample.finished_videos.at(-1) ?? sample.projects.at(-1);
  const border = sample.deadline === "overdue" ? "var(--danger)" : sample.deadline === "due_soon" ? "var(--warn)" : undefined;
  return (
    <article className="card stack" style={{ padding: 16, gap: 10, ...(border && { borderColor: border, borderWidth: 2 }) }}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <strong>{sample.product_title ?? sample.product_id}</strong>
        <DeadlinePill sample={sample} />
      </div>
      <div className="row small">
        <span className="muted">{`Requested ${sample.requested_on}`}</span>
        <label className="row">
          <span className="muted">Arrived</span>
          <input className="input" type="date" style={{ width: "auto" }} disabled={busy} value={sample.received_on ?? ""} onChange={(event) => onChange({ received_on: event.target.value || null })} />
        </label>
        <label className="row">
          <span className="muted">Post by</span>
          <input className="input" type="date" style={{ width: "auto" }} disabled={busy} value={sample.post_by ?? ""} onChange={(event) => onChange({ post_by: event.target.value || null })} />
        </label>
        <label className="row">
          <span className="muted">Status</span>
          <select className="input" style={{ width: "auto" }} disabled={busy} value={sample.status} onChange={(event) => onChange({ status: event.target.value as SampleStatus })}>
            {STATUSES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
      </div>
      <div className="row small">
        <span>{`${sample.collaboration === "target" ? "Target" : "Open"} collaboration${sample.commission_rate !== null ? ` · ${sample.commission_rate}% commission` : ""}`}</span>
        {sample.note && <span className="muted">{sample.note}</span>}
      </div>
      <div className="row">
        <span className="small muted">
          {sample.finished_videos.length
            ? `${sample.finished_videos.length} finished ${sample.finished_videos.length === 1 ? "video" : "videos"}`
            : sample.projects.length ? "Video in progress, not finished yet" : "No video yet"}
        </span>
        {latest && <Link className="btn btn-sm" to={`/studio/${latest}`}>Open in studio</Link>}
        <button className="btn btn-sm" disabled={start.isPending} onClick={() => start.mutate()}>
          <Sparkles size={14} aria-hidden="true" />{sample.projects.length ? "Make another video" : "Make a video"}
        </button>
        {sample.status === "requested" && <button className="btn btn-sm" disabled={busy} onClick={() => onChange({ received_on: today() })}>It arrived today</button>}
        {sample.status === "received" && <button className="btn btn-sm btn-ok" disabled={busy} onClick={() => onChange({ status: "posted", posted_on: today() })}>Mark posted</button>}
        <button className="icon-button" aria-label="Remove sample" title="Remove sample" disabled={busy} onClick={onRemove}><Trash2 size={16} /></button>
      </div>
      <ErrorNote error={start.error} />
    </article>
  );
}
