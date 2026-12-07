import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { OriginalityNote } from "../../components/OriginalityNote";
import { ErrorNote, Spinner } from "../../components/ui";
import { API } from "../../hooks/useStudio";
import { getJson, postJson } from "../../services/http";
import type { PhotoPostInfo } from "../../types/studio";

/** A TikTok photo post made from the approved scene images: no video call, one more post per product. */
export function PhotoPost({ productId }: { productId: string }) {
  const client = useQueryClient();
  const key = ["photos", productId];
  const post = useQuery({ queryKey: key, queryFn: ({ signal }) => getJson<PhotoPostInfo | null>(`${API}/${productId}/photos`, signal) });
  const make = useMutation({
    mutationFn: () => postJson<PhotoPostInfo>(`${API}/${productId}/photos`),
    onSuccess: (data) => client.setQueryData(key, data),
  });
  const info = post.data;
  const numbers = Array.from({ length: info?.slides ?? 0 }, (_, index) => index + 1);
  return (
    <div className="card pad stack">
      <h2>Photo post</h2>
      <p className="muted small">
        The approved scene images become slides with each scene&apos;s on-screen text; the last one shows the price. It costs no video. Post them as photos in TikTok and tag the product.
      </p>
      {info && (
        <>
          <div className="row" style={{ flexWrap: "wrap", gap: 8 }}>
            {numbers.map((number) => (
              <img key={`${number}-${info.made_at}`} src={`${API}/${productId}/photos/${number}?v=${encodeURIComponent(info.made_at)}`} alt={`Slide ${number}`} style={{ height: 200, borderRadius: 8 }} />
            ))}
          </div>
          {info.flagged.length > 0 && <div className="notice notice-warn small">{`TikTok does not allow: ${info.flagged.join(", ")}. Change the on-screen text of that scene and make the slides again.`}</div>}
          <div>
            <a className="btn btn-sm" href={`${API}/${productId}/photos.zip`}><Download size={14} aria-hidden="true" />Download slides, caption and checklist</a>
          </div>
          <OriginalityNote url={`${API}/${productId}/originality?output=photos`} version={info.made_at} />
        </>
      )}
      <div>
        <button className="btn" disabled={make.isPending} onClick={() => make.mutate()}>
          {make.isPending ? <><Spinner />Making…</> : info ? "Make the slides again" : "Make a photo post"}
        </button>
      </div>
      <ErrorNote error={make.error ?? post.error} />
    </div>
  );
}
