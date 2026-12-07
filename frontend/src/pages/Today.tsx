import { CalendarCheck, CalendarPlus, Check, Download, SkipForward, Trash2 } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Empty, ErrorNote, PageHead, Skeleton } from "../components/ui";
import { useAccounts } from "../hooks/useResults";
import { TODAY_API, useBoard, usePlanActions, usePlans } from "../hooks/useToday";
import type { Account, Platform } from "../types/results";
import type { Cadence, Plan, Todo, TodoKind, TodoSource } from "../types/today";
import { WeekReview } from "./today/WeekReview";

const PLATFORMS: [Platform, string][] = [["tiktok", "TikTok"], ["facebook", "Facebook"], ["instagram", "Instagram"], ["youtube", "YouTube"]];
/** The groups of the to-do list, in the order they are shown. */
const GROUPS: [TodoKind, string][] = [
  ["sample", "Sample deadlines"],
  ["planned", "Due from your calendar"],
  ["measure", "Add the numbers"],
  ["refresh", "Give these another chance"],
  ["cadence", "Your posting rhythm"],
  ["post", "Ready to post"],
  ["series", "Next in your series"],
  ["trend", "Worth a video"],
];
const CADENCE_PILL = { low: "pill-warn", on_track: "pill-ok", full: "pill-quiet" } as const;
const sourceKey = (source: TodoSource) => `${source.source_kind}|${source.source_id}|${source.variant_id ?? ""}`;
const toLocalInput = (date: Date) => new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
const tomorrowEvening = () => {
  const date = new Date();
  date.setDate(date.getDate() + 1);
  date.setHours(19, 0, 0, 0);
  return toLocalInput(date);
};
const day = (iso: string) => new Date(iso).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "short" });
const time = (iso: string) => new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });

export function TodayPage() {
  const board = useBoard();
  const plans = usePlans();
  const accounts = useAccounts();
  const actions = usePlanActions();
  const [chosen, setChosen] = useState("");
  const calendar = useRef<HTMLElement>(null);
  if (board.isLoading || plans.isLoading) return <div className="page"><Skeleton /></div>;
  if (board.error || !board.data) return <div className="page"><ErrorNote error={board.error ?? new Error("No data")} /></div>;
  const { items, cadence, rules } = board.data;
  const ready = items.filter((item) => item.kind === "post" && item.source);
  const planIt = (source: TodoSource) => {
    setChosen(sourceKey(source));
    calendar.current?.scrollIntoView({ behavior: "smooth" });
  };

  return (
    <div className="page">
      <PageHead
        title="Today"
        text="What to do next, most urgent first: deadlines, numbers to add, videos ready to post. Nothing is posted for you: you post, then record it."
      />
      <div className="row">
        {cadence.map((row) => <CadencePill key={row.account_id ?? row.platform} row={row} />)}
      </div>
      <div className="notice">
        <div>{`Posting ${rules.weekly_min}-${rules.weekly_max} times a week per account gives more views per post than once a week, but more than ${rules.weekly_max} adds little. Post each video once, on one account, and put the silent version on another day than the main video.`}</div>
      </div>

      {items.length ? (
        GROUPS.map(([kind, heading]) => {
          const group = items.filter((item) => item.kind === kind);
          return group.length ? (
            <section key={kind} className="stack" aria-label={heading}>
              <h2>{heading}</h2>
              {group.map((item) => <TodoCard key={item.id} item={item} onPlan={planIt} />)}
            </section>
          ) : null;
        })
      ) : (
        <Empty icon={<CalendarCheck size={32} aria-hidden="true" />} title="Nothing to do right now" text="Make a video, or come back after your next post." />
      )}

      <WeekReview />

      <section ref={calendar} className="stack" aria-labelledby="calendar">
        <h2 id="calendar">Posting calendar</h2>
        <p className="muted">Plan when you will post. It only reminds you here; paste the link of the post when you have made it.</p>
        <ErrorNote error={actions.add.error ?? actions.done.error ?? actions.skip.error ?? actions.remove.error} />
        <div className="row">
          <a className="btn btn-sm" href={`${TODAY_API}/plans.ics`} download="posting-calendar.ics"><Download size={14} aria-hidden="true" />Add to my phone calendar</a>
          <span className="muted small">Downloads your open plans as a calendar file (30-minute alert). The tool does not post for you.</span>
        </div>
        <PlanForm ready={ready} accounts={accounts.data?.items ?? []} chosen={chosen} onChoose={setChosen} add={actions.add.mutate} busy={actions.add.isPending} />
        <Week plans={plans.data?.items ?? []} actions={actions} />
      </section>
    </div>
  );
}

function CadencePill({ row }: { row: Cadence }) {
  const platform = PLATFORMS.find(([value]) => value === row.platform)?.[1] ?? row.platform;
  const name = row.account_label ? `${row.account_label} (${platform})` : platform;
  const planned = row.planned_7d ? `, ${row.planned_7d} planned` : "";
  return <span className={`pill ${CADENCE_PILL[row.state]}`}>{`${name}: ${row.posted_7d} posted in 7 days${planned}`}</span>;
}

function TodoCard({ item, onPlan }: { item: Todo; onPlan: (source: TodoSource) => void }) {
  return (
    <article className="card stack" style={{ padding: 16, gap: 8 }}>
      <strong>{item.title}</strong>
      <p className="muted small">{item.why}</p>
      <div className="row">
        <Link className="btn btn-sm btn-primary" to={item.link}>Open</Link>
        {item.source && <button className="btn btn-sm" onClick={() => onPlan(item.source!)}><CalendarPlus size={14} aria-hidden="true" />Plan it</button>}
      </div>
    </article>
  );
}

function PlanForm({ ready, accounts, chosen, onChoose, add, busy }: {
  ready: Todo[];
  accounts: Account[];
  chosen: string;
  onChoose: (key: string) => void;
  add: (body: { source_kind: TodoSource["source_kind"]; source_id: string; variant_id: string | null; platform: Platform; planned_at: string; account_id?: string }) => void;
  busy: boolean;
}) {
  const [platform, setPlatform] = useState<Platform>("tiktok");
  const [account, setAccount] = useState("");
  const [when, setWhen] = useState(tomorrowEvening());
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const item = ready.find((candidate) => sourceKey(candidate.source!) === chosen);
    if (item?.source) add({ ...item.source, platform, planned_at: new Date(when).toISOString(), ...(account && { account_id: account }) });
  };
  if (!ready.length) return <p className="muted small">Finished outputs that are not posted or planned will appear here to plan.</p>;
  return (
    <form className="card row" style={{ padding: 16, alignItems: "flex-end" }} onSubmit={submit}>
      <label className="field" style={{ flex: "2 1 260px" }}>
        Output
        <select className="input" required value={chosen} onChange={(event) => onChoose(event.target.value)}>
          <option value="">Choose a finished output</option>
          {ready.map((item) => <option key={item.id} value={sourceKey(item.source!)}>{item.title.replace(/^Post /, "")}</option>)}
        </select>
      </label>
      <label className="field">
        Platform
        <select className="input" value={platform} onChange={(event) => { setPlatform(event.target.value as Platform); setAccount(""); }}>
          {PLATFORMS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </label>
      <label className="field">
        Account
        <select className="input" value={account} onChange={(event) => setAccount(event.target.value)}>
          <option value="">No account</option>
          {accounts.filter((item) => item.platform === platform).map((item) => <option key={item.account_id} value={item.account_id}>{item.label}</option>)}
        </select>
      </label>
      <label className="field">Post at<input className="input" type="datetime-local" required value={when} onChange={(event) => setWhen(event.target.value)} /></label>
      <button className="btn btn-primary" type="submit" disabled={busy || !chosen}><CalendarPlus size={16} aria-hidden="true" />Add to calendar</button>
    </form>
  );
}

function Week({ plans, actions }: { plans: Plan[]; actions: ReturnType<typeof usePlanActions> }) {
  if (!plans.length) return <Empty icon={<CalendarCheck size={32} aria-hidden="true" />} title="Nothing planned" text="Plan a post above and it shows here by day." />;
  const days = [...new Set(plans.map((plan) => day(plan.planned_at)))];
  return (
    <div className="stack">
      {days.map((label) => (
        <div key={label} className="stack" style={{ gap: 8 }}>
          <strong>{label}</strong>
          {plans.filter((plan) => day(plan.planned_at) === label).map((plan) => <PlanCard key={plan.plan_id} plan={plan} actions={actions} />)}
        </div>
      ))}
    </div>
  );
}

function PlanCard({ plan, actions }: { plan: Plan; actions: ReturnType<typeof usePlanActions> }) {
  const [url, setUrl] = useState("");
  const [closing, setClosing] = useState(false);
  const open = plan.status === "planned";
  const submit = (event: FormEvent) => {
    event.preventDefault();
    actions.done.mutate({ planId: plan.plan_id, postUrl: url.trim() }, { onSuccess: () => setClosing(false) });
  };
  return (
    <article className="card stack" style={{ padding: 14, gap: 8, ...(!open && { opacity: 0.7 }) }}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <span><strong>{time(plan.planned_at)}</strong>{` · ${plan.name} · ${plan.account_label ? `${plan.account_label} (${plan.platform_name})` : plan.platform_name}`}</span>
        <span className={`pill ${plan.status === "done" ? "pill-ok" : plan.status === "skipped" ? "pill-quiet" : ""}`}>{plan.status === "planned" ? "Planned" : plan.status === "done" ? "Posted" : "Skipped"}</span>
      </div>
      {plan.warnings.length > 0 && (
        <div className="notice notice-warn"><ul>{plan.warnings.map((warning) => <li key={warning.code + warning.message}>{warning.message}</li>)}</ul></div>
      )}
      {open && (
        <div className="row">
          <Link className="btn btn-sm" to={plan.link}>Open</Link>
          <button className="btn btn-sm btn-ok" onClick={() => setClosing(!closing)}><Check size={14} aria-hidden="true" />I posted it</button>
          <button className="btn btn-sm" disabled={actions.skip.isPending} onClick={() => actions.skip.mutate(plan.plan_id)}><SkipForward size={14} aria-hidden="true" />Skip</button>
          <button className="icon-button" aria-label="Remove plan" title="Remove plan" disabled={actions.remove.isPending} onClick={() => actions.remove.mutate(plan.plan_id)}><Trash2 size={16} /></button>
        </div>
      )}
      {open && closing && (
        <form className="row" onSubmit={submit}>
          <input className="input" type="url" required placeholder="Paste the link of the post" aria-label="Link of the post" style={{ flex: "1 1 300px" }} value={url} onChange={(event) => setUrl(event.target.value)} />
          <button className="btn btn-sm btn-primary" type="submit" disabled={actions.done.isPending || !url.trim()}>Save to Results</button>
        </form>
      )}
    </article>
  );
}
