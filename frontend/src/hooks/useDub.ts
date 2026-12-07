import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { deleteJson, getJson, postJson, putFile, putJson } from "../services/http";
import type { DubRecord } from "../types/dub";

export const DUB_API = "/api/v1/dubs";

const busy = (record: DubRecord | undefined) => record?.status === "running";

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

export interface DubUpload {
  file: File;
  sourceUrl: string;
  creator: string;
  title: string;
}

export function useDubActions(dubId: string | undefined) {
  const client = useQueryClient();
  const refresh = (record?: DubRecord) => {
    if (record) client.setQueryData(["dub", record.dub_id], record);
    return client.invalidateQueries({ queryKey: ["dubs"] });
  };
  const upload = useMutation({
    mutationFn: ({ file, sourceUrl, creator, title }: DubUpload) => {
      const query = new URLSearchParams({ source_url: sourceUrl, creator, title, rights: "confirmed" });
      return putFile<DubRecord>(`${DUB_API}/upload?${query}`, file);
    },
    onSuccess: refresh,
  });
  const translate = useMutation({ mutationFn: () => postJson<DubRecord>(`${DUB_API}/${dubId}/translate`), onSuccess: refresh });
  const editLines = useMutation({
    mutationFn: (lines: { index: number; text: string }[]) => putJson<DubRecord>(`${DUB_API}/${dubId}/lines`, { lines }),
    onSuccess: refresh,
  });
  const dub = useMutation({
    mutationFn: (options: { captions: boolean; music: boolean }) => postJson<DubRecord>(`${DUB_API}/${dubId}/dub`, options),
    onSuccess: refresh,
  });
  const remove = useMutation({ mutationFn: () => deleteJson<{ deleted: boolean }>(`${DUB_API}/${dubId}`), onSuccess: () => refresh() });
  return { upload, translate, editLines, dub, remove };
}
