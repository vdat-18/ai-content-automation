import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { deleteJson, getJson, postJson } from "../services/http";
import type { ImportReport, LearnReport, Ledger, Metrics, NewPost, Post } from "../types/results";

export const RESULTS_API = "/api/v1/results";

export const useLedger = () =>
  useQuery({ queryKey: ["results"], queryFn: ({ signal }) => getJson<Ledger>(RESULTS_API, signal) });

export function useLearnFromResults() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => postJson<LearnReport>(`${RESULTS_API}/learn`),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["creative-knowledge"] }),
  });
}

export function useResultActions() {
  const client = useQueryClient();
  const refresh = () => void client.invalidateQueries({ queryKey: ["results"] });
  return {
    add: useMutation({ mutationFn: (body: NewPost) => postJson<Post>(`${RESULTS_API}/posts`, body), onSuccess: refresh }),
    remove: useMutation({ mutationFn: (postId: string) => deleteJson<{ deleted: boolean }>(`${RESULTS_API}/posts/${postId}`), onSuccess: refresh }),
    measure: useMutation({
      mutationFn: ({ postId, metrics }: { postId: string; metrics: Partial<Metrics> & { captured_at?: string } }) =>
        postJson<Post>(`${RESULTS_API}/posts/${postId}/metrics`, metrics),
      onSuccess: refresh,
    }),
    forget: useMutation({ mutationFn: (snapshotId: string) => deleteJson<{ deleted: boolean }>(`${RESULTS_API}/metrics/${snapshotId}`), onSuccess: refresh }),
    importCsv: useMutation({ mutationFn: (csv: string) => postJson<ImportReport>(`${RESULTS_API}/import`, { csv }), onSuccess: refresh }),
  };
}
