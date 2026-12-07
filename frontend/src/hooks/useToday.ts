import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { deleteJson, getJson, patchJson, postJson, putJson } from "../services/http";
import type { Board, NewPlan, Plan, PlanChanges, WeekReview } from "../types/today";

export const TODAY_API = "/api/v1/today";

export const useBoard = () =>
  useQuery({ queryKey: ["today"], queryFn: ({ signal }) => getJson<Board>(TODAY_API, signal) });

export const useWeek = () =>
  useQuery({ queryKey: ["week"], queryFn: ({ signal }) => getJson<WeekReview>(`${TODAY_API}/week`, signal) });

export const usePlans = () =>
  useQuery({ queryKey: ["today-plans"], queryFn: ({ signal }) => getJson<{ items: Plan[] }>(`${TODAY_API}/plans`, signal) });

export function usePlanActions() {
  const client = useQueryClient();
  const refresh = () => {
    for (const key of ["today", "today-plans", "results", "week"]) void client.invalidateQueries({ queryKey: [key] });
  };
  return {
    add: useMutation({ mutationFn: (body: NewPlan) => postJson<Plan>(`${TODAY_API}/plans`, body), onSuccess: refresh }),
    done: useMutation({
      mutationFn: ({ planId, postUrl }: { planId: string; postUrl: string }) =>
        postJson<{ plan: Plan }>(`${TODAY_API}/plans/${planId}/done`, { post_url: postUrl }),
      onSuccess: refresh,
    }),
    change: useMutation({
      mutationFn: ({ planId, changes }: { planId: string; changes: PlanChanges }) => patchJson<Plan>(`${TODAY_API}/plans/${planId}`, changes),
      onSuccess: refresh,
    }),
    target: useMutation({
      mutationFn: (postsPerDay: number) => putJson<{ posts_per_day: number }>(`${TODAY_API}/target`, { posts_per_day: postsPerDay }),
      onSuccess: refresh,
    }),
    skip: useMutation({ mutationFn: (planId: string) => postJson<Plan>(`${TODAY_API}/plans/${planId}/skip`), onSuccess: refresh }),
    remove: useMutation({ mutationFn: (planId: string) => deleteJson<{ deleted: boolean }>(`${TODAY_API}/plans/${planId}`), onSuccess: refresh }),
  };
}
