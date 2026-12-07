import { Download, Languages, Mic, Trash2, Upload } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Empty, ErrorNote, PageHead, Skeleton, Spinner } from "../components/ui";
import { DUB_API, useDub, useDubActions, useDubs } from "../hooks/useDub";
import type { DubRecord, DubStatus } from "../types/dub";

const STATUS: Record<DubStatus, [string, string]> = {
  uploaded: ["Uploaded", "pill-quiet"],
  running: ["Working", "pill-warn"],
  translated: ["Translated", ""],
  ready: ["Ready", "pill-ok"],
  failed: ["Stopped", "pill-warn"],
};

export function DubPage() {
  const { dubId } = useParams();
  const dubs = useDubs();
  return (
    <div className="page">
      <PageHead title="Dub a video" text="Take a video you may reuse, say it again in Vietnamese and post it with the source credited." />
      <UploadCard />
      {dubs.isLoading ? <Skeleton /> : (dubs.data ?? []).length === 0 ? (
        <Empty icon={<Mic size={32} aria-hidden="true" />} title="No dubbed video yet" text="Upload a video above, or send one from the browser extension on Douyin." />
      ) : (
        <div className="stack">
          {(dubs.data ?? []).map((record) => <DubCard key={record.dub_id} record={record} open={record.dub_id === dubId} />)}
        </div>
      )}
    </div>
  );
}

function UploadCard() {
  const navigate = useNavigate();
  const { upload } = useDubActions(undefined);
  const [file, setFile] = useState<File | null>(null);
  const [sourceUrl, setSourceUrl] = useState("");
  const [creator, setCreator] = useState("");
  const [title, setTitle] = useState("");
  const [rights, setRights] = useState(false);
  const ready = Boolean(file && sourceUrl.trim() && rights);
  return (
    <section className="card pad stack" aria-labelledby="dub-upload">
      <div>
        <h2 id="dub-upload">1. Add the original video</h2>
        <p className="muted small">The video must be 1 to 180 seconds long. Its source is written on the dubbed video and in the caption.</p>
      </div>
      <label className="field">
        Video file
        <input type="file" accept="video/mp4,video/quicktime,video/webm" onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
      </label>
      <label className="field">
        Address of the original video
        <input className="input" type="url" placeholder="https://www.douyin.com/video/…" value={sourceUrl} onChange={(event) => setSourceUrl(event.target.value)} />
      </label>
      <div className="row">
        <label className="field">
          Creator (shown as the source)
          <input className="input" type="text" maxLength={60} placeholder="@name" value={creator} onChange={(event) => setCreator(event.target.value)} />
        </label>
        <label className="field">
          Title (only for you)
          <input className="input" type="text" maxLength={200} value={title} onChange={(event) => setTitle(event.target.value)} />
        </label>
      </div>
      <label className="row">
        <input type="checkbox" checked={rights} onChange={(event) => setRights(event.target.checked)} />
        I have the right to reuse this video.
      </label>
      <div className="notice notice-warn">Crediting the source is not a licence. Reuse only videos you own, that are licensed for reuse, or whose creator agreed.</div>
      <button
        className="btn btn-primary btn-lg"
        disabled={!ready || upload.isPending}
        onClick={() => file && upload.mutate({ file, sourceUrl: sourceUrl.trim(), creator, title }, { onSuccess: (record) => navigate(`/dub/${record.dub_id}`) })}
      >
        {upload.isPending ? <><Spinner />Uploading…</> : <><Upload size={18} aria-hidden="true" />Add video</>}
      </button>
      <ErrorNote error={upload.error} />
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
        <span className="muted small">{record.seconds ? `${record.seconds} s` : ""}</span>
      </button>
      {expanded && <DubDetail dubId={record.dub_id} />}
    </article>
  );
}

function DubDetail({ dubId }: { dubId: string }) {
  const query = useDub(dubId);
  const { translate, editLines, dub, remove } = useDubActions(dubId);
  const [edits, setEdits] = useState<Record<number, string>>({});
  const [captions, setCaptions] = useState(true);
  const [music, setMusic] = useState(true);
  const record = query.data;
  if (!record) return <Skeleton />;
  const running = record.status === "running";
  const pieces = record.segments ?? [];
  const changed = Object.entries(edits).map(([index, text]) => ({ index: Number(index), text }));
  const dubIt = () => dub.mutate({ captions, music });
  return (
    <div className="stack">
      <p className="muted small">
        {"Source: "}<a href={record.source_url} target="_blank" rel="noopener noreferrer">{record.source_url}</a>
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
                onChange={(event) => setEdits({ ...edits, [index]: event.target.value })}
              />
            </label>
          ))}
          <ErrorNote error={editLines.error} />
          <div className="row">
            <label className="row"><input type="checkbox" checked={captions} onChange={(event) => setCaptions(event.target.checked)} />Burn in captions</label>
            <label className="row"><input type="checkbox" checked={music} onChange={(event) => setMusic(event.target.checked)} />Add background music</label>
          </div>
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

      {record.package && record.status === "ready" && <PostPackage dubId={dubId} record={record} />}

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

function PostPackage({ dubId, record }: { dubId: string; record: DubRecord }) {
  const post = record.package;
  if (!post) return null;
  return (
    <div className="stack">
      <h3>4. Post it</h3>
      <div className="notice notice-warn">{post.ai_label_reminder}</div>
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
      <div className="row">
        <a className="btn btn-primary" href={`${DUB_API}/${dubId}/package`}><Download size={18} aria-hidden="true" />Download the package (zip)</a>
        <a className="btn" href={`${DUB_API}/${dubId}/video?download=true`}>Download video only</a>
      </div>
    </div>
  );
}
