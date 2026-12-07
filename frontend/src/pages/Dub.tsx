import { Download, Languages, Mic, Play, Trash2, Upload } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { OriginalityNote } from "../components/OriginalityNote";
import { PreflightCard } from "../components/PreflightCard";
import { Empty, ErrorNote, PageHead, PostingChecklist, Skeleton, Spinner } from "../components/ui";
import { DEFAULT_OPTIONS, DUB_API, useDub, useDubActions, useDubAllWaiting, useDubBatch, useDubs, useDubUsage, type DubUpload } from "../hooks/useDub";
import { webUrl } from "../lib/links";
import type { DubOptions, DubRecord, DubStatus } from "../types/dub";

const STATUS: Record<DubStatus, [string, string]> = {
  uploaded: ["Uploaded", "pill-quiet"],
  running: ["Working", "pill-warn"],
  translated: ["Translated", ""],
  ready: ["Ready", "pill-ok"],
  failed: ["Stopped", "pill-warn"],
};

const CALL_NAMES: Record<string, string> = { translate: "translation", shorten: "shortened lines", voice: "voice readings", post: "caption" };

export function DubPage() {
  const { dubId } = useParams();
  const dubs = useDubs();
  const all = useDubAllWaiting();
  const waiting = (dubs.data ?? []).filter((record) => record.status === "uploaded" || record.status === "translated");
  return (
    <div className="page">
      <PageHead
        title="Dub a video"
        text="Take videos you may reuse, say them again in Vietnamese and post them with the source credited."
        actions={waiting.length > 0 && (
          <button className="btn" disabled={all.isPending} onClick={() => all.mutate(waiting)}>
            <Play size={18} aria-hidden="true" />{`Dub all waiting (${waiting.length})`}
          </button>
        )}
      />
      <ErrorNote error={all.error} />
      <UploadCard />
      {dubs.isLoading ? <Skeleton /> : (dubs.data ?? []).length === 0 ? (
        <Empty icon={<Mic size={32} aria-hidden="true" />} title="No dubbed video yet" text="Upload videos above, or send one from the browser extension on Douyin." />
      ) : (
        <div className="stack">
          {(dubs.data ?? []).map((record) => <DubCard key={record.dub_id} record={record} open={record.dub_id === dubId} />)}
        </div>
      )}
    </div>
  );
}

const emptyRow = (file: File): DubUpload => ({ file, sourceUrl: "", creator: "", title: file.name.replace(/\.[^.]+$/, ""), start: "", end: "" });

function OptionBoxes({ options, onChange, disabled }: { options: DubOptions; onChange: (options: DubOptions) => void; disabled?: boolean }) {
  const box = (key: keyof DubOptions, label: string) => (
    <label className="row">
      <input type="checkbox" checked={options[key]} disabled={disabled} onChange={(event) => onChange({ ...options, [key]: event.target.checked })} />
      {label}
    </label>
  );
  return (
    <div className="row">
      {box("captions", "Burn in captions")}
      {box("music", "Add background music")}
      {box("original", "Keep the original sound quietly")}
      {box("ad_label", "Mark as an ad (Quảng cáo)")}
    </div>
  );
}

function UploadCard() {
  const navigate = useNavigate();
  const batch = useDubBatch();
  const [rows, setRows] = useState<DubUpload[]>([]);
  const [rights, setRights] = useState(false);
  const [auto, setAuto] = useState(false);
  const [options, setOptions] = useState<DubOptions>(DEFAULT_OPTIONS);
  const ready = rows.length > 0 && rows.every((row) => row.sourceUrl.trim()) && rights;
  const change = (index: number, patch: Partial<DubUpload>) => setRows(rows.map((row, at) => (at === index ? { ...row, ...patch } : row)));
  const send = () =>
    batch.mutate(
      { uploads: rows.map((row) => ({ ...row, sourceUrl: row.sourceUrl.trim() })), auto, options },
      {
        onSuccess: (made) => {
          setRows([]);
          if (made.length === 1) navigate(`/dub/${made[0].dub_id}`);
        },
      },
    );
  return (
    <section className="card pad stack" aria-labelledby="dub-upload">
      <div>
        <h2 id="dub-upload">1. Add the original videos</h2>
        <p className="muted small">One or several videos. Each is dubbed from 1 to 180 seconds: for a longer video, give the part to keep. The source is written on the dubbed video and in the caption.</p>
      </div>
      <label className="field">
        Video files
        <input type="file" multiple accept="video/mp4,video/quicktime,video/webm" onChange={(event) => setRows(Array.from(event.target.files ?? []).map(emptyRow))} />
      </label>
      {rows.map((row, index) => (
        <fieldset className="card pad stack" key={`${row.file.name}-${index}`}>
          <legend className="small"><strong>{row.file.name}</strong></legend>
          <label className="field">
            Address of the original video
            <input className="input" type="url" placeholder="https://www.douyin.com/video/…" value={row.sourceUrl} onChange={(event) => change(index, { sourceUrl: event.target.value })} />
          </label>
          <div className="row">
            <label className="field">
              Creator (shown as the source)
              <input className="input" type="text" maxLength={60} placeholder="@name" value={row.creator} onChange={(event) => change(index, { creator: event.target.value })} />
            </label>
            <label className="field">
              Keep from (seconds)
              <input className="input" type="number" min={0} step="0.1" placeholder="start" value={row.start} onChange={(event) => change(index, { start: event.target.value })} />
            </label>
            <label className="field">
              Keep until (seconds)
              <input className="input" type="number" min={0} step="0.1" placeholder="end" value={row.end} onChange={(event) => change(index, { end: event.target.value })} />
            </label>
          </div>
        </fieldset>
      ))}
      <label className="row">
        <input type="checkbox" checked={auto} onChange={(event) => setAuto(event.target.checked)} />
        Translate and dub them by themselves (you can still change the lines and dub again)
      </label>
      {auto && <OptionBoxes options={options} onChange={setOptions} />}
      <label className="row">
        <input type="checkbox" checked={rights} onChange={(event) => setRights(event.target.checked)} />
        I have the right to reuse these videos.
      </label>
      <div className="notice notice-warn">Crediting the source is not a licence. Reuse only videos you own, that are licensed for reuse, or whose creator agreed.</div>
      <button className="btn btn-primary btn-lg" disabled={!ready || batch.isPending} onClick={send}>
        {batch.isPending ? <><Spinner />Uploading…</> : <><Upload size={18} aria-hidden="true" />{rows.length > 1 ? `Add ${rows.length} videos` : "Add video"}</>}
      </button>
      <ErrorNote error={batch.error} />
    </section>
  );
}

function DubCard({ record, open }: { record: DubRecord; open: boolean }) {
  const [expanded, setExpanded] = useState(open);
  useEffect(() => setExpanded(open), [open]);
  const [label, tone] = STATUS[record.status];
  return (
    <article className="card pad stack">
      <button className="row link" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
        <strong>{record.title || record.creator || record.source_url}</strong>
        <span className={`pill ${tone}`}>{label}</span>
        <span className="muted small">{record.status === "running" ? record.message : record.seconds ? `${record.seconds} s` : ""}</span>
      </button>
      {expanded && <DubDetail dubId={record.dub_id} />}
    </article>
  );
}

function DubDetail({ dubId }: { dubId: string }) {
  const query = useDub(dubId);
  const { translate, editLines, dub, remove } = useDubActions(dubId);
  const [edits, setEdits] = useState<Record<number, string>>({});
  const [options, setOptions] = useState<DubOptions>(DEFAULT_OPTIONS);
  const record = query.data;
  if (!record) return <Skeleton />;
  const running = record.status === "running";
  const pieces = record.segments ?? [];
  const changed = Object.entries(edits).map(([index, text]) => ({ index: Number(index), text }));
  const dubIt = () => dub.mutate(options);
  return (
    <div className="stack">
      <p className="muted small">
        {"Source: "}{webUrl(record.source_url) ? <a href={webUrl(record.source_url)} target="_blank" rel="noopener noreferrer">{record.source_url}</a> : record.source_url}
      </p>
      {record.status === "failed" && <div className="notice notice-error" role="alert">{record.message}</div>}
      {running && <div className="notice"><Spinner />{record.message || "Working…"}</div>}
      <div className="row">
        <video src={`${DUB_API}/${dubId}/source`} controls playsInline preload="metadata" aria-label="Original video" style={{ maxHeight: 360 }} />
        {record.status === "ready" && (
          <video src={`${DUB_API}/${dubId}/video`} poster={`${DUB_API}/${dubId}/cover`} controls playsInline preload="metadata" aria-label="Dubbed video" style={{ maxHeight: 360 }} />
        )}
      </div>

      <h3>2. Translate</h3>
      <button className="btn" disabled={running || translate.isPending} onClick={() => translate.mutate()}>
        <Languages size={18} aria-hidden="true" />{pieces.length ? "Translate again" : "Listen and translate to Vietnamese"}
      </button>
      <ErrorNote error={translate.error} />

      {pieces.length > 0 && (
        <>
          <h3>3. Check the Vietnamese lines</h3>
          <p className="muted small">{`The original is in ${record.source_language ?? "an unknown language"}. A line that is too long for its moment is read faster, up to a limit.`}</p>
          {pieces.map((piece, index) => (
            <label className="field" key={`${piece.start}-${index}`}>
              {`${piece.start.toFixed(1)} s · ${piece.text}`}
              <textarea
                rows={2}
                value={edits[index] ?? piece.vi}
                disabled={running}
                aria-invalid={Boolean(piece.flags?.length)}
                onChange={(event) => setEdits({ ...edits, [index]: event.target.value })}
              />
              {piece.flags && piece.flags.length > 0 && (
                <span className="notice notice-warn small">{`TikTok does not allow: ${piece.flags.join(", ")}. Rewrite this line.`}</span>
              )}
            </label>
          ))}
          <ErrorNote error={editLines.error} />
          <OptionBoxes options={options} onChange={setOptions} disabled={running} />
          <button
            className="btn btn-primary btn-lg"
            disabled={running || dub.isPending || editLines.isPending}
            onClick={() => (changed.length ? editLines.mutate(changed, { onSuccess: () => { setEdits({}); dubIt(); } }) : dubIt())}
          >
            <Mic size={18} aria-hidden="true" />{record.status === "ready" ? "Make the dubbed video again" : "Make the dubbed video"}
          </button>
          <ErrorNote error={dub.error} />
        </>
      )}

      {record.package && record.status === "ready" && <OwnPart dubId={dubId} record={record} />}
      {record.package && record.status === "ready" && <PostPackage dubId={dubId} record={record} />}
      <Usage dubId={dubId} status={record.status} />

      <button
        className="btn btn-sm"
        disabled={running || remove.isPending}
        onClick={() => window.confirm("Remove this video and everything made from it?") && remove.mutate()}
      >
        <Trash2 size={16} aria-hidden="true" />Remove
      </button>
      <ErrorNote error={remove.error} />
    </div>
  );
}

function Usage({ dubId, status }: { dubId: string; status: string }) {
  const usage = useDubUsage(dubId, status);
  const calls = Object.entries(usage.data?.calls ?? {});
  if (!calls.length) return null;
  const costs = usage.data?.costs ?? [];
  return (
    <p className="muted small">
      {`Paid calls so far: ${calls.map(([kind, count]) => `${count} ${CALL_NAMES[kind] ?? kind}`).join(", ")}`}
      {costs.length > 0 && ` · ${costs.map((cost) => `${cost.amount} ${cost.currency}`).join(", ")}`}
    </p>
  );
}

function OwnPart({ dubId, record }: { dubId: string; record: DubRecord }) {
  const { ownPart } = useDubActions(dubId);
  return (
    <div className="stack">
      <h3>4. Add your own part</h3>
      <p className="muted small">
        Film 3 to 60 seconds of your own: your face, your voice, the real product in your hands, what you think of it. It plays before the dub.
        TikTok Shop counts a video that only changes the voice as unoriginal, so the video cannot be downloaded without it.
      </p>
      {record.own_seconds ? (
        <div className="row">
          <video key={record.own_seconds} src={`${DUB_API}/${dubId}/own`} controls playsInline preload="metadata" aria-label="Your own part" style={{ maxHeight: 240 }} />
          <span className="muted small">{`Your part: ${record.own_seconds} s, at the start of the video`}</span>
        </div>
      ) : null}
      <label className="field">
        {record.own_seconds ? "Replace your part" : "Your part (a video with sound)"}
        <input
          type="file"
          accept="video/mp4,video/quicktime,video/webm"
          disabled={ownPart.isPending}
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) ownPart.mutate(file);
            event.target.value = "";
          }}
        />
      </label>
      {ownPart.isPending && <div className="notice"><Spinner />Putting your part first…</div>}
      <ErrorNote error={ownPart.error} />
    </div>
  );
}

function PostPackage({ dubId, record }: { dubId: string; record: DubRecord }) {
  const post = record.package;
  if (!post) return null;
  const flaggedPieces = post.flagged_pieces ?? [];
  return (
    <div className="stack">
      <h3>5. Post it</h3>
      <div className="notice notice-warn">{post.ai_label_reminder}</div>
      {flaggedPieces.length > 0 && (
        <div className="notice notice-error" role="alert">{`Lines ${flaggedPieces.join(", ")} say words TikTok does not allow. Rewrite them above and make the video again before you post.`}</div>
      )}
      {post.too_fast_pieces.length > 0 && (
        <div className="notice">{`Lines ${post.too_fast_pieces.join(", ")} are read very fast. Shorten them above and make the video again.`}</div>
      )}
      {post.captions.map((caption, index) => (
        <label className="field" key={caption}>
          {`Caption ${index + 1}`}
          <textarea readOnly rows={5} value={caption} />
        </label>
      ))}
      <p className="muted small">{post.hashtags.join(" ")}</p>
      <PostingChecklist steps={post.checklist} />
      {record.own_seconds ? (
        <>
          <div className="row">
            <a className="btn btn-primary" href={`${DUB_API}/${dubId}/package`}><Download size={18} aria-hidden="true" />Download the package (zip)</a>
            <a className="btn" href={`${DUB_API}/${dubId}/video?download=true`}>Download video only</a>
            <a className="btn" href={`${DUB_API}/${dubId}/subtitles.srt`}>Download subtitles (.srt)</a>
            <a className="btn" href={`${DUB_API}/${dubId}/transcript.txt`}>Download transcript</a>
          </div>
          <OriginalityNote url={`${DUB_API}/${dubId}/originality`} version={String(record.own_seconds)} />
          <PreflightCard url={`${DUB_API}/${dubId}/preflight`} originalityUrl={`${DUB_API}/${dubId}/originality`} version={String(record.own_seconds)} />
        </>
      ) : (
        <div className="notice notice-warn">Add your own part above to download the video.</div>
      )}
    </div>
  );
}
