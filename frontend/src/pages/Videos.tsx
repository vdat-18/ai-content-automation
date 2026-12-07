import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Film, Plus } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Empty, ErrorNote, PageHead, Skeleton } from "../components/ui";
import { API, useBriefs, useOutputs, useProducts } from "../hooks/useStudio";
import { productOf } from "../lib/studio";
import { postJson } from "../services/http";
import type { BatchResult } from "../types/studio";
import { VideoCard } from "./Home";
import { CostsTab } from "./videos/CostsTab";

type Tab = "all" | "finished" | "working" | "costs";

export function VideosPage() {
  const [tab, setTab] = useState<Tab>("all");
  const outputs = useOutputs();
  const briefs = useBriefs();
  const products = useProducts();
  const client = useQueryClient();
  const further = useMutation({
    mutationFn: (ids: string[]) => postJson<BatchResult[]>(`${API}/batch`, { product_ids: ids }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["pipeline"] }),
  });
  if (outputs.isLoading || briefs.isLoading) return <div className="page"><Skeleton /></div>;
  const finished = outputs.data ?? [];
  const finishedIds = new Set(finished.map((item) => item.product_id));
  const imageById = new Map((products.data ?? []).map((product) => [product.product_id, product.images[0]]));
  const working = (briefs.data ?? []).filter((record) => !finishedIds.has(record.product_id));
  const shown = { finished: ["all", "finished"].includes(tab) ? finished : [], working: ["all", "working"].includes(tab) ? working : [] };
  const queued = further.data?.filter((item) => item.status === "queued").length ?? 0;
  const skipped = further.data?.filter((item) => item.status === "skipped") ?? [];

  return (
    <div className="page">
      <PageHead
        title="My videos"
        text="Every video you made or are still making."
        actions={<Link className="btn btn-primary" to="/products"><Plus size={18} aria-hidden="true" />Make a new video</Link>}
      />
      <div className="tabs" role="tablist" aria-label="Filter videos">
        {([["all", "All"], ["finished", "Finished"], ["working", "In progress"], ["costs", "Costs"]] as [Tab, string][]).map(([id, label]) => (
          <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}>{label}</button>
        ))}
      </div>
      {tab !== "costs" && tab !== "finished" && working.length > 0 && (
        <div className="row" style={{ flexWrap: "wrap" }}>
          <button className="btn" disabled={further.isPending} onClick={() => further.mutate(working.slice(0, 20).map((record) => record.product_id))}>
            {further.isPending ? "Starting…" : "Take every video in progress one step further"}
          </button>
          <span className="muted small">Each makes its next part (the other scenes, or the video once every scene is approved) and stops where you need to look. 2 are made at a time.</span>
        </div>
      )}
      <ErrorNote error={further.error} />
      {further.data && (
        <div className="notice small" role="status">
          {`${queued} started.`}
          {skipped.length > 0 && ` ${skipped.length} waiting for you: ${[...new Set(skipped.map((item) => item.message))].join("; ")}.`}
        </div>
      )}
      {tab === "costs" ? (
        <CostsTab />
      ) : shown.finished.length + shown.working.length === 0 ? (
        <Empty icon={<Film size={32} aria-hidden="true" />} title="Nothing here yet" text="Pick a product to make your first video." />
      ) : (
        <div className="video-grid">
          {shown.working.map((record) => (
            <Link key={record.product_id} to={`/studio/${record.product_id}`} className="video-card">
              <div className="cover">
                {imageById.get(productOf(record.product_id)) && <img src={imageById.get(productOf(record.product_id))} alt="" loading="lazy" referrerPolicy="no-referrer" />}
                <span className="tag pill pill-warn">In progress</span>
              </div>
              <div><strong>{record.brief.title}</strong><span className="muted small">{`${record.brief.shots?.length ?? 0} scenes`}</span></div>
            </Link>
          ))}
          {shown.finished.map((item) => <VideoCard key={item.product_id} item={item} />)}
        </div>
      )}
    </div>
  );
}
