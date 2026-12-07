import { useCostSummary } from "../../hooks/useResults";
import { money } from "../../lib/money";
import { platformName } from "../../lib/studio";
import type { CostExtreme } from "../../types/results";

function Extreme({ label, post }: { label: string; post: CostExtreme | null }) {
  if (!post) return null;
  return (
    <div>
      <div className="small muted">{label}</div>
      <a href={post.post_url} target="_blank" rel="noopener noreferrer">{`${post.source_label} on ${platformName(post.platform)}`}</a>
      <div className="small">{`${money(post.per_1k_views)} per 1,000 views (${money(post.vnd)} for ${post.views.toLocaleString("en-US")} views)`}</div>
    </div>
  );
}

export function CostCard() {
  const cost = useCostSummary();
  if (!cost.data) return null;
  const data = cost.data;
  return (
    <section className="card stack" style={{ padding: 18 }}>
      <h2>Cost and return</h2>
      <div className="row" style={{ gap: 24 }}>
        <div><div className="small muted">Spent on posted videos</div><strong>{money(data.spent_vnd)}</strong></div>
        <div><div className="small muted">Views (posts with a known cost)</div><strong>{data.views.toLocaleString("en-US")}</strong></div>
        <div><div className="small muted">Cost per 1,000 views</div><strong>{money(data.per_1k_views)}</strong></div>
        <div>
          <div className="small muted">Made but never posted</div>
          <strong>{`${data.unposted_outputs} ${data.unposted_outputs === 1 ? "output" : "outputs"}, ${money(data.unposted_vnd)}`}</strong>
        </div>
      </div>
      <div className="row" style={{ gap: 24 }}>
        <Extreme label="Cheapest per 1,000 views" post={data.cheapest} />
        {data.dearest && data.dearest.post_id !== data.cheapest?.post_id && <Extreme label="Most expensive per 1,000 views" post={data.dearest} />}
      </div>
      <p className="small muted">
        {data.posts > 0 && `${data.posts_without_cost} of ${data.posts} posts have no known cost and are left out${data.unposted_unknown ? `, as are ${data.unposted_unknown} unposted projects` : ""}. `}
        Only paid video clips and voice readings are priced; images and AI text are not, so a cost is a minimum. A project's cost is split between the posts made from it. Samples are small, views are not sales, and the cost leaves out your own time.
      </p>
    </section>
  );
}
