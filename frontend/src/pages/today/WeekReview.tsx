import { Link } from "react-router-dom";
import { ErrorNote, Skeleton } from "../../components/ui";
import { useWeek } from "../../hooks/useToday";
import type { WeekGroup, WeekPost } from "../../types/today";

const STATE = {
  low: { pill: "pill-warn", text: "below target" },
  on_track: { pill: "pill-ok", text: "on target" },
  high: { pill: "pill-quiet", text: "above target" },
} as const;
const number = (value: number) => Math.round(value).toLocaleString("en-US");

function PostLine({ heading, post }: { heading: string; post: WeekPost }) {
  const traits = [post.video_format, post.hook_type && `${post.hook_type} hook`, post.music === null ? null : post.music ? "with music" : "no music"].filter(Boolean);
  return (
    <li>
      <strong>{`${heading}: `}</strong>
      {`${post.name}, ${post.ratio}× the usual (${number(post.views)} views after a day)`}
      {traits.length > 0 && <span className="muted">{` · ${traits.join(" · ")}`}</span>}
      {post.hook_text && <span className="muted">{` · “${post.hook_text}”`}</span>}
    </li>
  );
}

const hasContent = (group: WeekGroup) => group.days_since_last !== null || group.best !== null || group.worst !== null || group.unmeasured > 0 || group.baseline !== null;

function Group({ group, min, max }: { group: WeekGroup; min: number; max: number }) {
  const state = STATE[group.state];
  return (
    <article className="card stack" style={{ padding: 14, gap: 8 }}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <strong>{group.label}</strong>
        <span className={`pill ${state.pill}`}>{`${group.posted_7d} posted · ${state.text} (${min}-${max} a week)`}</span>
      </div>
      <ul className="small stack" style={{ gap: 4 }}>
        {group.days_since_last !== null && <li className="muted">{`Last post ${group.days_since_last} days ago${group.planned_7d ? `; ${group.planned_7d} planned in the next 7 days` : ""}.`}</li>}
        {group.best && <PostLine heading={group.worst ? "Best" : "Only post with numbers"} post={group.best} />}
        {group.worst && <PostLine heading="Worst" post={group.worst} />}
        {group.unmeasured > 0 && <li className="muted">{`${group.unmeasured} without numbers from 24 hours after posting yet.`}</li>}
        {group.baseline && <li className="muted">{`Usual views ${number(group.baseline.median_views)}, from ${group.baseline.posts} ${group.baseline.posts === 1 ? "post" : "posts"}${group.baseline.few ? " (too few to trust)" : ""}.`}</li>}
      </ul>
    </article>
  );
}

/** The last 7 days per account and a short list of what to do next week; every line comes from
 * the ledgers by plain rules, and what is thin is said so. */
export function WeekReview() {
  const week = useWeek();
  if (week.isLoading) return <Skeleton />;
  if (week.error || !week.data) return <ErrorNote error={week.error ?? new Error("No data")} />;
  const { groups, formats, questions, samples, actions, notes, target } = week.data;
  const compared = [["video format", formats.video_format], ["hook type", formats.hook_type]] as const;
  return (
    <section className="stack" aria-labelledby="week">
      <h2 id="week">This week</h2>
      <p className="muted">The last 7 days per account, compared with that account's own usual views.</p>
      {groups.filter(hasContent).map((group) => <Group key={group.key} group={group} min={target.min} max={target.max} />)}

      {compared.some(([, found]) => found) && (
        <div className="card stack" style={{ padding: 14, gap: 6 }}>
          <strong>Best this week</strong>
          <ul className="small stack" style={{ gap: 4 }}>
            {compared.map(([label, found]) => found && (
              <li key={label}>{`Best ${label}: ${found.value}, median ${found.median_ratio}× the usual, from ${found.posts} posts`}{found.few && <span className="pill pill-warn" style={{ marginLeft: 8 }}>few</span>}</li>
            ))}
          </ul>
        </div>
      )}

      {(questions.unanswered > 0 || samples.length > 0) && (
        <div className="card stack" style={{ padding: 14, gap: 6 }}>
          {questions.unanswered > 0 && (
            <>
              <strong>{`${questions.unanswered} ${questions.unanswered === 1 ? "question is" : "questions are"} waiting in comments`}</strong>
              <ul className="small stack" style={{ gap: 4 }}>
                {questions.top.map((question) => <li key={question.comment_id}>{`“${question.text}”`}<span className="muted">{` · ${question.post_name}${question.likes ? ` · ${question.likes} likes` : ""}`}</span></li>)}
              </ul>
            </>
          )}
          {samples.length > 0 && <span className="small">{`Samples due: ${samples.map((sample) => `${sample.name} (${sample.state === "overdue" ? "overdue" : `by ${sample.post_by}`})`).join(", ")}`}</span>}
        </div>
      )}

      {notes.length > 0 && (
        <div className="notice"><ul>{notes.map((note) => <li key={note}>{note}</li>)}</ul></div>
      )}

      <h3>Next week</h3>
      {actions.length ? (
        <ol className="stack" style={{ gap: 8 }}>
          {actions.map((action) => (
            <li key={action.id}>
              <strong>{action.title}</strong>
              <p className="muted small">{action.why}</p>
              <Link className="btn btn-sm" to={action.link}>Open</Link>
            </li>
          ))}
        </ol>
      ) : (
        <p className="muted">Nothing stands out from this week's numbers.</p>
      )}
    </section>
  );
}
