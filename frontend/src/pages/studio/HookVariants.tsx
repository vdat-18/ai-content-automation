import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { OriginalityNote } from "../../components/OriginalityNote";
import { ErrorNote, Spinner } from "../../components/ui";
import { API } from "../../hooks/useStudio";
import { getJson, postJson } from "../../services/http";
import type { HookOption } from "../../types/studio";

const ANGLES: Record<string, string> = { question: "Question", situation: "Situation", pain_benefit: "Pain and benefit" };

/** Other opening lines on the same clips: only the hook changes, so the video that sells shows which hook works. */
export function HookVariants({ productId }: { productId: string }) {
  const client = useQueryClient();
  const key = ["hooks", productId];
  const hooks = useQuery({ queryKey: key, queryFn: ({ signal }) => getJson<HookOption[]>(`${API}/${productId}/hooks`, signal) });
  const write = useMutation({
    mutationFn: () => postJson<HookOption[]>(`${API}/${productId}/hooks`),
    onSuccess: (data) => client.setQueryData(key, data),
  });
  const build = useMutation({
    mutationFn: (hookId: string) => postJson<{ video: string }>(`${API}/${productId}/hooks/${hookId}/video`),
    onSuccess: () => client.invalidateQueries({ queryKey: key }),
  });
  const list = hooks.data ?? [];
  return (
    <div className="card pad stack">
      <h2>Try other opening lines</h2>
      <p className="muted small">
        The AI writes 3 hooks. Each video keeps every clip, the captions and the music, and changes only the first line, so it costs one voice reading and no new clip.
        Post them on different days and keep the hook whose video sells.
      </p>
      {list.map((hook) => (
        <div className="caption-box stack" key={hook.id}>
          <p>
            <span className="pill">{`${hook.id.replace("hook_", "Hook ")} · ${ANGLES[hook.angle] ?? hook.angle}`}</span> {hook.text}
          </p>
          {hook.built ? (
            <>
              <div className="row">
                <video key={`${hook.id}-${build.submittedAt}`} src={`${API}/${productId}/hooks/${hook.id}/video`} controls playsInline preload="metadata" aria-label={`Video with ${hook.id}`} style={{ maxHeight: 240 }} />
                <a className="btn btn-sm" href={`${API}/${productId}/hooks/${hook.id}/video?download=true`}><Download size={14} aria-hidden="true" />Download</a>
              </div>
              <OriginalityNote url={`${API}/${productId}/originality?output=${hook.id}`} version={String(build.submittedAt)} />
            </>
          ) : (
            <div>
              <button className="btn btn-sm" disabled={build.isPending} onClick={() => build.mutate(hook.id)}>
                {build.isPending && build.variables === hook.id ? <><Spinner />Making…</> : "Make this video"}
              </button>
            </div>
          )}
        </div>
      ))}
      <ErrorNote error={build.error} />
      <div>
        <button className="btn" disabled={write.isPending || build.isPending} onClick={() => write.mutate()}>
          {write.isPending ? "Writing…" : list.length ? "Write new hooks (the ones above are replaced)" : "Write 3 hooks"}
        </button>
      </div>
      <ErrorNote error={write.error ?? hooks.error} />
    </div>
  );
}
