import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ErrorNote, Spinner } from "../../components/ui";
import { API } from "../../hooks/useStudio";
import { getJson, postJson, putJson } from "../../services/http";

type CoverInfo = { made_at?: string; variants: { id: string; shot_index: number }[]; picked: string | null; picked_at?: string };
const NAMES: Record<string, string> = { hook: "Hook scene", demo: "Demo scene", result: "Result scene" };

/** Up to three covers made from the approved scene images, each with the cover text; the picked one becomes the cover of the video and the posting pack. */
export function CoverPicker({ productId }: { productId: string }) {
  const client = useQueryClient();
  const key = ["covers", productId];
  const info = useQuery({ queryKey: key, queryFn: ({ signal }) => getJson<CoverInfo>(`${API}/${productId}/covers`, signal) });
  const refresh = () => client.invalidateQueries({ queryKey: key });
  const make = useMutation({ mutationFn: () => postJson<CoverInfo>(`${API}/${productId}/covers`), onSuccess: refresh });
  const pick = useMutation({
    mutationFn: (variant: string) => putJson<CoverInfo>(`${API}/${productId}/covers/pick`, { variant }),
    onSuccess: refresh,
  });
  const covers = info.data;
  const version = encodeURIComponent(`${covers?.made_at ?? ""}${covers?.picked_at ?? ""}`);
  return (
    <div className="card pad stack">
      <h2>Cover</h2>
      <p className="muted small">
        The cover shows in search results and on your profile. Make three options from your approved scene images, with the cover text and the search phrase, and pick one. It costs no model call.
      </p>
      {covers && covers.variants.length > 0 && (
        <div className="row">
          {covers.variants.map((variant) => (
            <div className="stack" key={variant.id}>
              <img src={`${API}/${productId}/covers/${variant.id}?v=${version}`} alt={NAMES[variant.id] ?? variant.id} style={{ height: 240, borderRadius: 8 }} />
              <button className={covers.picked === variant.id ? "btn btn-sm btn-primary" : "btn btn-sm"} disabled={pick.isPending || covers.picked === variant.id} onClick={() => pick.mutate(variant.id)}>
                {covers.picked === variant.id ? "In use" : `Use ${(NAMES[variant.id] ?? variant.id).toLowerCase()}`}
              </button>
            </div>
          ))}
        </div>
      )}
      <div>
        <button className="btn" disabled={make.isPending} onClick={() => make.mutate()}>
          {make.isPending ? <><Spinner />Making…</> : covers && covers.variants.length > 0 ? "Make them again" : "Make cover options"}
        </button>
      </div>
      <ErrorNote error={make.error ?? pick.error ?? info.error} />
    </div>
  );
}
