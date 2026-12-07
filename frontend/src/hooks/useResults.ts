import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { deleteJson, getJson, patchJson, postJson } from "../services/http";
import type {
  Account,
  BestHours,
  CostSummary,
  HookLists,
  ImportReport,
  LearnReport,
  Ledger,
  Metrics,
  NewPost,
  Platform,
  Post,
} from "../types/results";

export const RESULTS_API = "/api/v1/results";

/** `account` is an account id or "unassigned"; empty shows every post. */
export const useLedger = (account = "") =>
  useQuery({
    queryKey: ["results", account],
    queryFn: ({ signal }) => getJson<Ledger>(account ? `${RESULTS_API}?account=${encodeURIComponent(account)}` : RESULTS_API, signal),
    placeholderData: keepPreviousData,
  });

export const useCostSummary = () =>
  useQuery({ queryKey: ["results", "costs"], queryFn: ({ signal }) => getJson<CostSummary>(`${RESULTS_API}/costs`, signal) });

export const useHooks = () =>
  useQuery({ queryKey: ["results", "hooks"], queryFn: ({ signal }) => getJson<HookLists>(`${RESULTS_API}/hooks`, signal) });

export const useBestHours = (accountId: string) =>
  useQuery({
    queryKey: ["results", "best-hours", accountId],
    queryFn: ({ signal }) => getJson<BestHours>(`${RESULTS_API}/best-hours?account_id=${encodeURIComponent(accountId)}`, signal),
    enabled: Boolean(accountId),
  });

export const useAccounts = () =>
  useQuery({ queryKey: ["accounts"], queryFn: ({ signal }) => getJson<{ items: Account[] }>(`${RESULTS_API}/accounts`, signal) });

export function useAccountActions() {
  const client = useQueryClient();
  const refresh = () => {
    for (const key of ["accounts", "results", "today", "today-plans", "week"]) void client.invalidateQueries({ queryKey: [key] });
  };
  return {
    add: useMutation({ mutationFn: (body: { label: string; platform: Platform; niche: string }) => postJson<Account>(`${RESULTS_API}/accounts`, body), onSuccess: refresh }),
    change: useMutation({
      mutationFn: ({ id, ...body }: { id: string; label: string; niche: string }) => patchJson<Account>(`${RESULTS_API}/accounts/${id}`, body),
      onSuccess: refresh,
    }),
    remove: useMutation({ mutationFn: (id: string) => deleteJson<{ deleted: boolean }>(`${RESULTS_API}/accounts/${id}`), onSuccess: refresh }),
  };
}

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
