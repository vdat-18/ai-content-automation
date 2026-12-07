import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { deleteJson, getJson, postJson } from "../services/http";
import type { Experiment, ExperimentList, NewExperiment } from "../types/experiments";

export const EXPERIMENTS_API = "/api/v1/experiments";

export const useExperiments = () =>
  useQuery({ queryKey: ["experiments"], queryFn: ({ signal }) => getJson<ExperimentList>(EXPERIMENTS_API, signal) });

export function useExperimentActions() {
  const client = useQueryClient();
  const refresh = () => void client.invalidateQueries({ queryKey: ["experiments"] });
  return {
    create: useMutation({ mutationFn: (body: NewExperiment) => postJson<Experiment>(EXPERIMENTS_API, body), onSuccess: refresh }),
    remove: useMutation({ mutationFn: (id: string) => deleteJson<{ deleted: boolean }>(`${EXPERIMENTS_API}/${id}`), onSuccess: refresh }),
    link: useMutation({
      mutationFn: ({ id, variantId, postId }: { id: string; variantId: string; postId: string }) =>
        postJson<Experiment>(`${EXPERIMENTS_API}/${id}/posts`, { variant_id: variantId, post_id: postId }),
      onSuccess: refresh,
    }),
    unlink: useMutation({
      mutationFn: ({ id, postId }: { id: string; postId: string }) => deleteJson<Experiment>(`${EXPERIMENTS_API}/${id}/posts/${postId}`),
      onSuccess: refresh,
    }),
  };
}
