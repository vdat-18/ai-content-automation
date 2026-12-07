import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp } from "lucide-react";
import { useState } from "react";
import { ErrorNote, Spinner } from "../../components/ui";
import { API, useSeries } from "../../hooks/useStudio";
import { productOf, VIDEO_FORMATS } from "../../lib/studio";
import { deleteJson, putJson } from "../../services/http";
import type { Series } from "../../types/studio";

/** Number the videos of a product as Phần 1, 2, 3... in one TikTok playlist. */
export function SeriesCard({ projectId }: { projectId: string }) {
  const client = useQueryClient();
  const series = useSeries(projectId);
  const [name, setName] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: (body: { playlist_name?: string; project_order?: string[] } | null) =>
      body ? putJson<Series>(`${API}/${projectId}/series`, body) : deleteJson(`${API}/${projectId}/series`),
    onSuccess: () => {
      setName(null);
      void client.invalidateQueries({ queryKey: ["series", productOf(projectId)] });
    },
  });
  const data = series.data;
  if (!data) return <ErrorNote error={series.error} />;
  const parts = data.parts;
  const index = parts.findIndex((part) => part.project_id === projectId);
  const number = index >= 0 ? index + 1 : parts.length + 1;
  const move = (from: number, to: number) => {
    const order = parts.map((part) => part.project_id);
    [order[from], order[to]] = [order[to], order[from]];
    save.mutate({ project_order: order });
  };

  return (
    <section className="card pad stack" aria-labelledby="series">
      <div>
        <h2 id="series">Numbered series <span className="muted" style={{ fontWeight: 400, fontSize: 15 }}>(optional)</span></h2>
        <p className="muted small">Post the videos of this product as Phần 1, 2, 3 in one TikTok playlist. Each part takes a new selling angle and ends by teasing the next one, so viewers come back.</p>
      </div>
      <label className="row small">
        <input type="checkbox" checked={data.enabled} disabled={save.isPending} onChange={(event) => save.mutate(event.target.checked ? {} : null)} />
        Make this product's videos a series
        {save.isPending && <Spinner size={14} />}
      </label>
      {data.enabled && (
        <>
          <p className="small">{`This video is Phần ${number}.`}</p>
          <div className="row" style={{ alignItems: "flex-end" }}>
            <label className="field" style={{ flex: "1 1 240px" }}>
              Playlist name
              <input className="input" type="text" maxLength={100} value={name ?? data.playlist_name} onChange={(event) => setName(event.target.value)} />
            </label>
            {name !== null && name.trim() && name.trim() !== data.playlist_name && (
              <button type="button" className="btn btn-sm" disabled={save.isPending} onClick={() => save.mutate({ playlist_name: name })}>Save</button>
            )}
          </div>
          {parts.length > 0 && (
            <ol className="stack small" style={{ margin: 0, paddingLeft: 18, gap: 6 }}>
              {parts.map((part, at) => (
                <li key={part.project_id}>
                  <div className="row" style={{ justifyContent: "space-between" }}>
                    <span>
                      {`Phần ${part.part}: ${part.title || part.project_id}`}
                      {part.format && <span className="muted">{` · ${VIDEO_FORMATS[part.format].label}`}</span>}
                      {part.selling_angle && <span className="muted">{` · ${part.selling_angle}`}</span>}
                    </span>
                    <span className="row" style={{ gap: 4 }}>
                      <button type="button" className="btn btn-sm" aria-label={`Move Phần ${part.part} up`} disabled={at === 0 || save.isPending} onClick={() => move(at, at - 1)}><ArrowUp size={14} aria-hidden="true" /></button>
                      <button type="button" className="btn btn-sm" aria-label={`Move Phần ${part.part} down`} disabled={at === parts.length - 1 || save.isPending} onClick={() => move(at, at + 1)}><ArrowDown size={14} aria-hidden="true" /></button>
                    </span>
                  </div>
                </li>
              ))}
            </ol>
          )}
        </>
      )}
      <ErrorNote error={save.error} />
    </section>
  );
}
