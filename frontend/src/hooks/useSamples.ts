import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { deleteJson, getJson, patchJson, postJson } from "../services/http";
import type { NewSample, Sample, SampleChanges, SampleList } from "../types/samples";

export const SAMPLES_API = "/api/v1/samples";

export const useSamples = () =>
  useQuery({ queryKey: ["samples"], queryFn: ({ signal }) => getJson<SampleList>(SAMPLES_API, signal) });

export function useSampleActions() {
  const client = useQueryClient();
  const refresh = () => {
    void client.invalidateQueries({ queryKey: ["samples"] });
    void client.invalidateQueries({ queryKey: ["notifications"] });
  };
  return {
    add: useMutation({ mutationFn: (body: NewSample) => postJson<Sample>(SAMPLES_API, body), onSuccess: refresh }),
    change: useMutation({
      mutationFn: ({ sampleId, changes }: { sampleId: string; changes: SampleChanges }) =>
        patchJson<Sample>(`${SAMPLES_API}/${sampleId}`, changes),
      onSuccess: refresh,
    }),
    remove: useMutation({ mutationFn: (sampleId: string) => deleteJson<{ deleted: boolean }>(`${SAMPLES_API}/${sampleId}`), onSuccess: refresh }),
  };
}
