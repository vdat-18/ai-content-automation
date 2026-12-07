import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { deleteJson, getJson, postJson, putFile, putJson } from "../services/http";
import type { DubOptions, DubRecord, DubUsage } from "../types/dub";

export const DUB_API = "/api/v1/dubs";
export const DEFAULT_OPTIONS: DubOptions = { captions: true, music: true, original: false, ad_label: true };

const busy = (record: DubRecord | undefined) => record?.status === "running";

export interface DubUpload {
  file: File;
  sourceUrl: string;
  creator: string;
  title: string;
  /** seconds; empty keeps the whole video */
  start: string;
  end: string;
}

export const dubApi = {
  upload: ({ file, sourceUrl, creator, title, start, end }: DubUpload) => {
    const query = new URLSearchParams({ source_url: sourceUrl, creator, title, rights: "confirmed" });
    if (start.trim()) query.set("start", start.trim());
    if (end.trim()) query.set("end", end.trim());
    return putFile<DubRecord>(`${DUB_API}/upload?${query}`, file);
  },
  translate: (dubId: string, options?: DubOptions & { then_dub: boolean }) =>
    postJson<DubRecord>(`${DUB_API}/${dubId}/translate`, options),
  dub: (dubId: string, options: DubOptions) => postJson<DubRecord>(`${DUB_API}/${dubId}/dub`, options),
};

export const useDubs = () =>
  useQuery({
    queryKey: ["dubs"],
    queryFn: ({ signal }) => getJson<DubRecord[]>(DUB_API, signal),
    refetchInterval: (query) => (query.state.data?.some(busy) ? 3000 : false),
  });

export const useDub = (dubId: string | undefined) =>
  useQuery({
    queryKey: ["dub", dubId],
    queryFn: ({ signal }) => getJson<DubRecord>(`${DUB_API}/${dubId}`, signal),
    enabled: Boolean(dubId),
    refetchInterval: (query) => (busy(query.state.data) ? 2000 : false),
  });

export const useDubUsage = (dubId: string, status: string) =>
  useQuery({
    queryKey: ["dub-usage", dubId, status],
    queryFn: ({ signal }) => getJson<DubUsage>(`${DUB_API}/${dubId}/usage`, signal),
  });

export function useDubActions(dubId: string | undefined) {
  const client = useQueryClient();
  const refresh = (record?: DubRecord) => {
    if (record) client.setQueryData(["dub", record.dub_id], record);
    return client.invalidateQueries({ queryKey: ["dubs"] });
  };
  const translate = useMutation({ mutationFn: () => dubApi.translate(dubId ?? ""), onSuccess: refresh });
  const editLines = useMutation({
    mutationFn: (lines: { index: number; text: string }[]) => putJson<DubRecord>(`${DUB_API}/${dubId}/lines`, { lines }),
    onSuccess: refresh,
  });
  const dub = useMutation({ mutationFn: (options: DubOptions) => dubApi.dub(dubId ?? "", options), onSuccess: refresh });
  const ownPart = useMutation({ mutationFn: (file: File) => putFile<DubRecord>(`${DUB_API}/${dubId}/own`, file), onSuccess: refresh });
  const remove = useMutation({ mutationFn: () => deleteJson<{ deleted: boolean }>(`${DUB_API}/${dubId}`), onSuccess: () => refresh() });
  return { translate, editLines, dub, ownPart, remove };
}

/** Upload several videos one after another; with `auto` each is translated and dubbed by itself. */
export function useDubBatch() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ uploads, auto, options }: { uploads: DubUpload[]; auto: boolean; options: DubOptions }) => {
      const made: DubRecord[] = [];
      for (const upload of uploads) {
        const record = await dubApi.upload(upload);
        if (auto) await dubApi.translate(record.dub_id, { ...options, then_dub: true });
        made.push(record);
      }
      return made;
    },
    onSettled: () => client.invalidateQueries({ queryKey: ["dubs"] }),
  });
}

/** Start every video that waits: translate and dub the new ones, dub the translated ones. */
export function useDubAllWaiting() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (records: DubRecord[]) => {
      for (const record of records) {
        if (record.status === "uploaded") await dubApi.translate(record.dub_id, { ...DEFAULT_OPTIONS, then_dub: true });
        else if (record.status === "translated") await dubApi.dub(record.dub_id, DEFAULT_OPTIONS);
      }
    },
    onSettled: () => client.invalidateQueries({ queryKey: ["dubs"] }),
  });
}
