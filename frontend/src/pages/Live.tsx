import { Download, Plus, Scissors, Trash2, Upload, Video } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { OriginalityNote } from "../components/OriginalityNote";
import { Empty, ErrorNote, PageHead, PostingChecklist, Skeleton, Spinner } from "../components/ui";
import { DEFAULT_CUT, LIVE_API, useLive, useLiveActions, useLives, useLiveUpload } from "../hooks/useLive";
import { useProducts } from "../hooks/useStudio";
import type { LiveCandidate, LiveClip, LiveCutOptions, LiveRecord, LiveStatus } from "../types/live";

const STATUS: Record<LiveStatus, [string, string]> = {
  uploaded: ["Uploaded", "pill-quiet"],
  running: ["Working", "pill-warn"],
  ready: ["Ready", "pill-ok"],
  failed: ["Stopped", "pill-warn"],
};

const clock = (seconds: number) => {
  const whole = Math.round(seconds);
  const hours = Math.floor(whole / 3600);
  const minutes = String(Math.floor((whole % 3600) / 60)).padStart(hours ? 2 : 1, "0");
  return `${hours ? `${hours}:` : ""}${minutes}:${String(whole % 60).padStart(2, "0")}`;
};

export function LivePage() {
  const { liveId } = useParams();
  const lives = useLives();
  return (
    <div className="page">
      <PageHead
        title="LIVE clips"
        text="Cut short vertical clips from your own LIVE recording, one stretch for each product you talked about."
      />
      <UploadCard />
      {lives.isLoading ? <Skeleton /> : (lives.data ?? []).length === 0 ? (
        <Empty icon={<Video size={32} aria-hidden="true" />} title="No LIVE recording yet" text="Upload the recording of a LIVE you hosted. The stretches where you talk about a product are found for you." />
      ) : (
        <div className="stack">
          {(lives.data ?? []).map((record) => <LiveCard key={record.live_id} record={record} open={record.live_id === liveId} />)}
        </div>
      )}
    </div>
  );
}

function UploadCard() {
  const navigate = useNavigate();
  const upload = useLiveUpload();
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [own, setOwn] = useState(false);
  const send = () =>
    file && upload.mutate({ file, title: title.trim() || file.name.replace(/\.[^.]+$/, "") }, {
      onSuccess: (record) => {
        setFile(null);
        setTitle("");
        setOwn(false);
        navigate(`/live/${record.live_id}`);
      },
    });
  return (
    <section className="card pad stack" aria-labelledby="live-upload">
      <div>
        <h2 id="live-upload">1. Add your LIVE recording</h2>
        <p className="muted small">A recording from 30 seconds up to about 3 hours and 4 GB (mp4, mov or webm). It is kept on this computer and listened to here: nothing about the speech leaves it.</p>
      </div>
      <label className="field">
        Recording
        <input type="file" accept="video/mp4,video/quicktime,video/webm" onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
      </label>
      <label className="field">
        Name (optional)
        <input className="input" type="text" maxLength={200} value={title} onChange={(event) => setTitle(event.target.value)} />
      </label>
      <label className="row">
        <input type="checkbox" checked={own} onChange={(event) => setOwn(event.target.checked)} />
        This is my own LIVE.
      </label>
      <div className="notice notice-warn">Use only a LIVE you hosted yourself. Clips of someone else's LIVE are reused content and TikTok Shop counts them as unoriginal.</div>
      <button className="btn btn-primary btn-lg" disabled={!file || !own || upload.isPending} onClick={send}>
        {upload.isPending ? <><Spinner />Uploading…</> : <><Upload size={18} aria-hidden="true" />Add recording</>}
      </button>
      <ErrorNote error={upload.error} />
    </section>
  );
}

function LiveCard({ record, open }: { record: LiveRecord; open: boolean }) {
  const [expanded, setExpanded] = useState(open);
  useEffect(() => setExpanded(open), [open]);
  const [label, tone] = STATUS[record.status];
  return (
    <article className="card pad stack">
      <button className="row link" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
        <strong>{record.title || record.live_id}</strong>
        <span className={`pill ${tone}`}>{label}</span>
        <span className="muted small">{record.status === "running" ? record.message : record.seconds ? clock(record.seconds) : ""}</span>
      </button>
      {expanded && <LiveDetail liveId={record.live_id} />}
    </article>
  );
}

function LiveDetail({ liveId }: { liveId: string }) {
  const query = useLive(liveId);
  const { analyze, cut, remove } = useLiveActions(liveId);
  const [picked, setPicked] = useState<string[]>([]);
  const [options, setOptions] = useState<LiveCutOptions>(DEFAULT_CUT);
  const record = query.data;
  const groups = useMemo(() => {
    const byProduct = new Map<string, LiveCandidate[]>();
    for (const candidate of record?.candidates ?? []) {
      const key = candidate.product_id ?? "";
      byProduct.set(key, [...(byProduct.get(key) ?? []), candidate]);
    }
    return [...byProduct.entries()];
  }, [record?.candidates]);
  if (!record) return <Skeleton />;
  const running = record.status === "running";
  const toggle = (id: string) => setPicked(picked.includes(id) ? picked.filter((item) => item !== id) : [...picked, id]);
  const box = (key: keyof LiveCutOptions, label: string) => (
    <label className="row">
      <input type="checkbox" checked={options[key]} disabled={running} onChange={(event) => setOptions({ ...options, [key]: event.target.checked })} />
      {label}
    </label>
  );
  return (
    <div className="stack">
      {record.status === "failed" && <div className="notice notice-error" role="alert">{record.message}</div>}
      {running && <div className="notice"><Spinner />{record.message || "Working…"}</div>}
      <video id={`live-${liveId}`} src={`${LIVE_API}/${liveId}/source`} controls playsInline preload="metadata" aria-label="Your LIVE recording" style={{ maxHeight: 320 }} />

      <h3>2. Find the stretches</h3>
      <button className="btn" disabled={running || analyze.isPending} onClick={() => analyze.mutate()}>
        <Scissors size={18} aria-hidden="true" />{record.transcribed ? "Look for the products again" : "Listen and find the products"}
      </button>
      <p className="muted small">
        {record.transcribed
          ? "Stretches where a product is named again and again, grouped by product, the most talked-about first. Read the words to judge each one."
          : "Listening takes a while for a long recording (about the length of the LIVE on a computer without a graphics card). You can leave this page."}
      </p>
      <ErrorNote error={analyze.error} />

      {record.transcribed && groups.length === 0 && (
        <div className="notice">No product is named often enough. Collect the products you sold in the Products page and look again, or add a clip by its times below.</div>
      )}
      {groups.map(([productId, candidates]) => (
        <fieldset className="card pad stack" key={productId || "none"}>
          <legend><strong>{candidates[0].title || "No product"}</strong></legend>
          {candidates.map((candidate) => (
            <div className="stack" key={candidate.id}>
              <label className="row">
                <input type="checkbox" checked={picked.includes(candidate.id)} disabled={running} onChange={() => toggle(candidate.id)} />
                <strong>{`${clock(candidate.start)} – ${clock(candidate.end)}`}</strong>
                <span className="muted small">
                  {candidate.source === "manual"
                    ? `${candidate.seconds} s · added by hand`
                    : `${candidate.seconds} s · named ${candidate.mentions} times · ${candidate.density.toFixed(1)} per 100 words · ${Math.round(candidate.share * 100)}% of the sentences`}
                </span>
              </label>
              <p className="small" lang="vi">{candidate.text || "(nothing was said)"}</p>
              <button
                className="btn btn-sm"
                onClick={() => {
                  const video = document.getElementById(`live-${liveId}`) as HTMLVideoElement | null;
                  if (video) {
                    video.currentTime = candidate.start;
                    void video.play();
                  }
                }}
              >
                Watch it in the recording
              </button>
            </div>
          ))}
        </fieldset>
      ))}

      {record.transcribed && <ManualClip liveId={liveId} candidates={record.candidates} running={running} />}

      {record.transcribed && (
        <>
          <h3>3. Cut the clips</h3>
          <div className="row">
            {box("captions", "Burn in word captions")}
            {box("ad_label", "Mark as an ad (Quảng cáo)")}
            {box("price", "Show the product's price")}
            {box("music", "Add quiet background music")}
          </div>
          <p className="muted small">Your LIVE sound stays. Each clip is 9:16; a wide recording is fitted over a blurred copy of itself. The price comes from the collected product data: check it is still right.</p>
          <button
            className="btn btn-primary btn-lg"
            disabled={running || cut.isPending || picked.length === 0}
            onClick={() => cut.mutate({ ...options, candidate_ids: picked }, { onSuccess: () => setPicked([]) })}
          >
            <Scissors size={18} aria-hidden="true" />{picked.length ? `Cut ${picked.length} clip${picked.length > 1 ? "s" : ""}` : "Pick stretches above"}
          </button>
          <ErrorNote error={cut.error} />
        </>
      )}

      {record.clips.length > 0 && (
        <>
          <h3>4. Post them</h3>
          {record.clips.map((clip) => <ClipCard key={`${clip.n}-${clip.seconds}-${record.status}`} liveId={liveId} clip={clip} />)}
        </>
      )}

      <button
        className="btn btn-sm"
        disabled={running || remove.isPending}
        onClick={() => window.confirm("Remove this recording and every clip made from it?") && remove.mutate()}
      >
        <Trash2 size={16} aria-hidden="true" />Remove
      </button>
      <ErrorNote error={remove.error} />
    </div>
  );
}

function ManualClip({ liveId, candidates, running }: { liveId: string; candidates: LiveCandidate[]; running: boolean }) {
  const { addManual } = useLiveActions(liveId);
  const products = useProducts();
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [productId, setProductId] = useState("");
  const known = new Map(candidates.filter((c) => c.product_id).map((c) => [c.product_id as string, c.title]));
  for (const product of products.data ?? []) if (product.title) known.set(product.product_id, product.title);
  return (
    <div className="stack">
      <h3>Add a clip by its times</h3>
      <div className="row" style={{ alignItems: "flex-end" }}>
        <label className="field">
          From (seconds)
          <input className="input" type="number" min={0} step="0.1" value={start} onChange={(event) => setStart(event.target.value)} />
        </label>
        <label className="field">
          Until (seconds)
          <input className="input" type="number" min={0} step="0.1" value={end} onChange={(event) => setEnd(event.target.value)} />
        </label>
        <label className="field" style={{ flex: "2 1 220px" }}>
          Product (optional)
          <select className="input" value={productId} onChange={(event) => setProductId(event.target.value)}>
            <option value="">No product</option>
            {[...known.entries()].map(([id, title]) => <option key={id} value={id}>{title}</option>)}
          </select>
        </label>
        <button
          className="btn"
          disabled={running || addManual.isPending || !start || !end}
          onClick={() => addManual.mutate({ start: Number(start), end: Number(end), ...(productId && { product_id: productId }) }, { onSuccess: () => { setStart(""); setEnd(""); } })}
        >
          <Plus size={18} aria-hidden="true" />Add
        </button>
      </div>
      <p className="muted small">5 to 90 seconds. The clip starts and ends exactly where you say.</p>
      <ErrorNote error={addManual.error} />
    </div>
  );
}

function ClipCard({ liveId, clip }: { liveId: string; clip: LiveClip }) {
  const base = `${LIVE_API}/${liveId}/clips/${clip.n}`;
  return (
    <div className="card pad stack">
      <div className="row">
        <strong>{`Clip ${clip.n}: ${clip.title || "no product"}`}</strong>
        <span className="muted small">{`${clock(clip.start)} – ${clock(clip.end)} · ${clip.seconds} s`}</span>
      </div>
      <video src={`${base}/video`} poster={`${base}/cover`} controls playsInline preload="metadata" aria-label={`Clip ${clip.n}`} style={{ maxHeight: 360 }} />
      {clip.flagged.length > 0 && (
        <div className="notice notice-error" role="alert">{`This clip says words TikTok does not allow: ${clip.flagged.join(", ")}. Pick another stretch or cut it shorter.`}</div>
      )}
      {clip.caption && (
        <label className="field">
          Caption
          <textarea readOnly rows={4} value={clip.caption} />
        </label>
      )}
      <p className="muted small">{clip.hashtags.join(" ")}</p>
      <PostingChecklist steps={clip.checklist} />
      <div className="row">
        <a className="btn btn-primary" href={`${base}/package`}><Download size={18} aria-hidden="true" />Download the package (zip)</a>
        <a className="btn" href={`${base}/video?download=true`}>Download video only</a>
      </div>
      <OriginalityNote url={`${base}/originality`} version={`${clip.n}-${clip.start}-${clip.end}-${clip.seconds}`} />
    </div>
  );
}
