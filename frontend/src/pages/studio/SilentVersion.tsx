import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { OriginalityNote } from "../../components/OriginalityNote";
import { ErrorNote, Spinner } from "../../components/ui";
import { API } from "../../hooks/useStudio";
import { getJson, postJson } from "../../services/http";

type SilentInfo = { built: boolean; built_at: string | null; texts: string[]; music_track: { title: string } | null };

/** The same clips with no voice: big on-screen text and music, for people who watch with the sound off. */
export function SilentVersion({ productId }: { productId: string }) {
  const client = useQueryClient();
  const key = ["silent", productId];
  const info = useQuery({ queryKey: key, queryFn: ({ signal }) => getJson<SilentInfo>(`${API}/${productId}/silent`, signal) });
  const build = useMutation({
    mutationFn: () => postJson<{ video: string }>(`${API}/${productId}/silent/video`),
    onSuccess: () => client.invalidateQueries({ queryKey: key }),
  });
  const silent = info.data;
  const version = silent?.built_at ?? "";
  return (
    <div className="card pad stack">
      <h2>Silent version</h2>
      <p className="muted small">
        Many people scroll with the sound off. This version keeps every clip and shows each scene's on-screen text with a short line of what the voice says, in big letters, over music.
        It costs no clip and no voice reading. Post it on a different day from the main video.
      </p>
      {silent?.built && (
        <>
          <div className="row">
            <video key={version} src={`${API}/${productId}/silent/video`} poster={`${API}/${productId}/silent/cover?v=${encodeURIComponent(version)}`} controls playsInline preload="metadata" aria-label="Silent version" style={{ maxHeight: 240 }} />
            <div className="stack">
              <a className="btn btn-sm" href={`${API}/${productId}/silent/video?download=true`}><Download size={14} aria-hidden="true" />Download</a>
              {silent.music_track && <a className="btn btn-sm" href={`${API}/${productId}/silent/video?download=true&music=false`}><Download size={14} aria-hidden="true" />Without music</a>}
            </div>
          </div>
          <ol className="muted small">{silent.texts.map((text, index) => <li key={index}>{text}</li>)}</ol>
          <OriginalityNote url={`${API}/${productId}/originality?output=silent`} version={version} />
        </>
      )}
      <div>
        <button className="btn" disabled={build.isPending} onClick={() => build.mutate()}>
          {build.isPending ? <><Spinner />Making…</> : silent?.built ? "Make it again" : "Make the silent version"}
        </button>
      </div>
      <ErrorNote error={build.error ?? info.error} />
    </div>
  );
}
