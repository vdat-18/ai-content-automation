import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { deleteJson, getJson, postJson, putFile } from "../services/http";
import type { LiveCutOptions, LiveRecord } from "../types/live";

export const LIVE_API = "/api/v1/lives";
export const DEFAULT_CUT: LiveCutOptions = { captions: true, music: false, price: false, ad_label: true };

const busy = (record: LiveRecord | undefined) => record?.status === "running";

export const useLives = () =>
  useQuery({
    queryKey: ["lives"],
    queryFn: ({ signal }) => getJson<LiveRecord[]>(LIVE_API, signal),
    refetchInterval: (query) => (query.state.data?.some(busy) ? 3000 : false),
  });

export const useLive = (liveId: string | undefined) =>
  useQuery({
    queryKey: ["live", liveId],
    queryFn: ({ signal }) => getJson<LiveRecord>(`${LIVE_API}/${liveId}`, signal),
    enabled: Boolean(liveId),
    refetchInterval: (query) => (busy(query.state.data) ? 2000 : false),
  });

/** Upload the recording, then start listening to it. */
export function useLiveUpload() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ file, title }: { file: File; title: string }) => {
      const query = new URLSearchParams({ title, own_live: "confirmed" });
      const record = await putFile<LiveRecord>(`${LIVE_API}/upload?${query}`, file);
      return postJson<LiveRecord>(`${LIVE_API}/${record.live_id}/analyze`);
    },
    onSettled: () => client.invalidateQueries({ queryKey: ["lives"] }),
  });
}

export function useLiveActions(liveId: string) {
  const client = useQueryClient();
  const refresh = (record?: LiveRecord) => {
    if (record) client.setQueryData(["live", record.live_id], record);
    return client.invalidateQueries({ queryKey: ["lives"] });
  };
  const analyze = useMutation({ mutationFn: () => postJson<LiveRecord>(`${LIVE_API}/${liveId}/analyze`), onSuccess: refresh });
  const addManual = useMutation({
    mutationFn: (body: { start: number; end: number; product_id?: string }) => postJson<LiveRecord>(`${LIVE_API}/${liveId}/candidates`, body),
    onSuccess: refresh,
  });
  const cut = useMutation({
    mutationFn: (body: LiveCutOptions & { candidate_ids: string[] }) => postJson<LiveRecord>(`${LIVE_API}/${liveId}/cut`, body),
    onSuccess: refresh,
  });
  const remove = useMutation({ mutationFn: () => deleteJson<{ deleted: boolean }>(`${LIVE_API}/${liveId}`), onSuccess: () => refresh() });
  return { analyze, addManual, cut, remove };
}
