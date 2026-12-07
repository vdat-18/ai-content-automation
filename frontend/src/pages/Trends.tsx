import { TrendingUp } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Empty, ErrorNote, PageHead, Skeleton } from "../components/ui";
import { useBriefs } from "../hooks/useStudio";
import { useTrendActions, useTrends } from "../hooks/useTrends";
import type { BriefRecord } from "../types/studio";
import { MakeVideo } from "./trends/MakeVideo";
import { SearchSuggestions } from "./trends/SearchSuggestions";
import type { Factor, TrendKeyword, TrendOverview, TrendProduct, TrendSettings, TrendSource } from "../types/trends";

const FACTORS: [Factor, string][] = [["room", "Room (sales per creator)"], ["growth", "Growth"], ["commission", "Commission"], ["price", "Price band"], ["sample", "Free sample"]];
const SOURCES: Record<TrendSource, string> = { fastmoss: "FastMoss", kalodata: "Kalodata", creative_center: "Creative Center", search_insights: "Search Insights" };
const number = (value: number | null) => (value === null ? "–" : value.toLocaleString("en-US"));
const day = (iso: string) => iso.slice(0, 10);
const keywordOf = (record: BriefRecord) => (record.brief as { search_keyword?: string }).search_keyword ?? "";

export function TrendsPage() {
  const trends = useTrends();
  if (trends.isLoading) return <div className="page"><Skeleton /></div>;
  if (trends.error || !trends.data) return <div className="page"><ErrorNote error={trends.error ?? new Error("No data")} /></div>;
  const { products, keywords } = trends.data;
  return (
    <div className="page">
      <PageHead
        title="Trends"
        text="Products and keywords read from FastMoss, Kalodata, TikTok Creative Center and Creator Search Insights, on pages you opened and sent with the extension button “Send these trends to the tool”."
      />
      <div className="notice">
        <div>The sales, video and creator numbers of research tools are estimates, not TikTok’s own figures. The score only says which products to look at first, before you spend on a video; every part of it is shown.</div>
      </div>
      <Formula overview={trends.data} />
      {products.length ? (
        <ProductTable products={products} />
      ) : (
        <Empty icon={<TrendingUp size={32} aria-hidden="true" />} title="No trend products yet" text="Open a product list on FastMoss or Kalodata, wait for it to load and press “Send these trends to the tool” in the extension." />
      )}
      {keywords.length > 0 && <KeywordTable keywords={keywords} />}
      <SearchSuggestions />
    </div>
  );
}

function Formula({ overview }: { overview: TrendOverview }) {
  const { saveSettings } = useTrendActions();
  const [form, setForm] = useState<TrendSettings>(overview.settings);
  const { formula } = overview;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    saveSettings.mutate(form);
  };
  return (
    <details className="card stack" style={{ padding: 18 }}>
      <summary><strong>How the score is worked out, and your weights</strong></summary>
      <p className="small">Score = 100 × (sum of weight × part) ÷ (sum of weights). Each part is between 0 and 1; a part whose numbers are missing counts 0 and is shown as unknown.</p>
      <ul className="small">
        <li>{`Room: weekly sales ÷ (creators + 1) — videos when the creator count is missing, 30-day sales × 7 ÷ 30 when the 7-day number is missing — on a log scale where ${formula.room_full} or more a week per creator is 1. Growing demand that few creators share.`}</li>
        <li>{`Growth: the growth rate the tool shows, or the 7-day pace against the 30-day pace, from ${formula.growth_low}% (0) to +${formula.growth_high}% (1).`}</li>
        <li>{`Commission: the rate ÷ ${formula.commission_full}%, at most 1.`}</li>
        <li>Price band: 1 when the price is inside your band, else 0. Set the research tool to show prices in đồng.</li>
        <li>Free sample: 1 when the Samples page has a sample of it (asked for, in hand or posted) or the tool says a free sample is offered.</li>
      </ul>
      <form className="row" style={{ alignItems: "flex-end" }} onSubmit={submit}>
        {FACTORS.map(([factor, label]) => (
          <label key={factor} className="field" style={{ width: 150 }}>
            {label}
            <input className="input" type="number" min={0} max={100} step={1} required value={form.weights[factor]} onChange={(event) => setForm({ ...form, weights: { ...form.weights, [factor]: Number(event.target.value) } })} />
          </label>
        ))}
        <label className="field" style={{ width: 150 }}>Lowest price (đ)<input className="input" type="number" min={0} step={1000} required value={form.price_min} onChange={(event) => setForm({ ...form, price_min: Number(event.target.value) })} /></label>
        <label className="field" style={{ width: 150 }}>Highest price (đ)<input className="input" type="number" min={0} step={1000} required value={form.price_max} onChange={(event) => setForm({ ...form, price_max: Number(event.target.value) })} /></label>
        <button className="btn btn-primary" type="submit" disabled={saveSettings.isPending}>Save weights</button>
      </form>
      <ErrorNote error={saveSettings.error} />
    </details>
  );
}

function ProductTable({ products }: { products: TrendProduct[] }) {
  return (
    <section className="card stack" style={{ padding: 18 }}>
      <h2>Products by opportunity</h2>
      <table className="table small">
        <thead><tr><th>#</th><th>Product</th><th>Score</th><th>Why</th><th>Price</th><th>Commission</th><th>Sales 7d / 30d</th><th>Growth</th><th>Creators / videos</th><th>From</th><th /></tr></thead>
        <tbody>
          {products.map((product, index) => (
            <tr key={product.key}>
              <td>{index + 1}</td>
              <td>
                {product.url ? <a href={product.url} target="_blank" rel="noopener noreferrer">{product.name || product.product_ref}</a> : product.name}
                {product.product_id && <span className="pill pill-ok" style={{ marginLeft: 8 }} title={product.product_title ?? ""}>Collected</span>}
              </td>
              <td><strong>{product.score}</strong></td>
              <td>
                {product.why.map((part) => (
                  <div key={part.factor} className={part.value === null ? "muted" : undefined}>{`${part.factor}: ${part.points}/${part.max_points} · ${part.detail}`}</div>
                ))}
              </td>
              <td>{number(product.price)}</td>
              <td>{product.commission_rate === null ? "–" : `${product.commission_rate}%`}</td>
              <td>{`${number(product.sales_7d)} / ${number(product.sales_30d)}`}</td>
              <td>{product.growth_rate === null ? "–" : `${product.growth_rate > 0 ? "+" : ""}${product.growth_rate}%`}</td>
              <td>{`${number(product.creators)} / ${number(product.videos)}`}</td>
              <td>{`${product.sources.map((source) => SOURCES[source]).join(", ")} · ${day(product.captured_at)}`}</td>
              <td><MakeVideo product={product} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function KeywordTable({ keywords }: { keywords: TrendKeyword[] }) {
  const briefs = useBriefs();
  const { applyKeyword } = useTrendActions();
  const [project, setProject] = useState("");
  const record = (briefs.data ?? []).find((item) => item.product_id === project);
  return (
    <section className="card stack" style={{ padding: 18 }}>
      <h2>Keywords, hashtags and topics</h2>
      <p className="small muted">Pick a video, then press “Use this keyword” to make a keyword its search keyword (the phrase the posting pack puts in the cover, caption and pinned comment). Nothing else in the script changes.</p>
      <label className="field" style={{ maxWidth: 420 }}>
        Video
        <select className="input" value={project} onChange={(event) => setProject(event.target.value)}>
          <option value="">Choose a video with a script</option>
          {(briefs.data ?? []).map((item) => (
            <option key={item.product_id} value={item.product_id}>{`${item.brief.title || item.product_id}${keywordOf(item) ? ` — now “${keywordOf(item)}”` : ""}`}</option>
          ))}
        </select>
      </label>
      <ErrorNote error={applyKeyword.error ?? briefs.error} />
      <table className="table small">
        <thead><tr><th>Keyword</th><th>Kind</th><th>Popularity</th><th>Change</th><th>Posts</th><th>Content gap</th><th>From</th><th /></tr></thead>
        <tbody>
          {keywords.map((keyword) => (
            <tr key={keyword.signal_id}>
              <td>{keyword.name}</td>
              <td>{keyword.keyword_kind ?? "–"}</td>
              <td>{keyword.popularity ?? "–"}</td>
              <td>{keyword.popularity_change === null ? "–" : `${keyword.popularity_change > 0 ? "+" : ""}${keyword.popularity_change}%`}</td>
              <td>{number(keyword.posts)}</td>
              <td>{keyword.content_gap ? <span className="pill pill-ok">Content gap</span> : "–"}</td>
              <td>{`${SOURCES[keyword.source]} · ${day(keyword.captured_at)}`}</td>
              <td>
                <button
                  className="btn btn-sm"
                  disabled={!record || applyKeyword.isPending || keywordOf(record) === keyword.name.replace(/^#/, "")}
                  onClick={() => record && applyKeyword.mutate({ record, keyword: keyword.name.replace(/^#/, "") })}
                >
                  Use this keyword
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
