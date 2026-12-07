import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getJson, putJson } from "../services/http";
import type { BriefRecord } from "../types/studio";
import type { TrendOverview, TrendSettings } from "../types/trends";
import { API as PRODUCTS_API } from "./useStudio";

export const TRENDS_API = "/api/v1/trends";

export const useTrends = () =>
  useQuery({ queryKey: ["trends"], queryFn: ({ signal }) => getJson<TrendOverview>(TRENDS_API, signal) });

export function useTrendActions() {
  const client = useQueryClient();
  return {
    saveSettings: useMutation({
      mutationFn: (settings: TrendSettings) => putJson<TrendSettings>(`${TRENDS_API}/settings`, settings),
      onSuccess: () => void client.invalidateQueries({ queryKey: ["trends"] }),
    }),
    /** Sets the search keyword of a video's brief through the brief update, keeping its review status. */
    applyKeyword: useMutation({
      mutationFn: ({ record, keyword }: { record: BriefRecord; keyword: string }) =>
        putJson<BriefRecord>(`${PRODUCTS_API}/${record.product_id}/brief`, { brief: { search_keyword: keyword }, status: record.status }),
      onSuccess: (record) => {
        void client.invalidateQueries({ queryKey: ["briefs"] });
        void client.invalidateQueries({ queryKey: ["brief", record.product_id] });
      },
    }),
  };
}
