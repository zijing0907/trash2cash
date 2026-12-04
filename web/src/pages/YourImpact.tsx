import { useQuery } from "@tanstack/react-query";
import { Check } from "lucide-react";
import { Link } from "react-router";

import { BinBadge } from "../components/BinBadge";
import { Skeleton } from "../components/Skeleton";
import { ErrorNote } from "../components/ui";
import { api } from "../lib/api";
import { kg } from "../lib/format";
import { binInfo } from "../lib/recycling";
import type { Impact, Milestone } from "../lib/types";

const DATE = new Intl.DateTimeFormat("en-MY", { day: "numeric", month: "short", year: "numeric" });
const date = (iso: string) => DATE.format(new Date(iso));

/** The resident's own impact (Phase 9b): what they handed in, by bin, and the milestones it reached. Weighed
 * deposits only, so every figure here was put on a scale by staff. */
export function YourImpact() {
  const q = useQuery({ queryKey: ["points", "impact"], queryFn: api.impact });
  return (
    <section className="account__section impact" aria-labelledby="impact-head">
      <h2 id="impact-head">Your impact</h2>
      {q.isPending && <Skeleton label="Loading your impact…" lines={3} />}
      {q.error && <ErrorNote onRetry={() => void q.refetch()}>{q.error.message}</ErrorNote>}
      {q.data && <ImpactBody impact={q.data} />}
    </section>
  );
}

function ImpactBody({ impact: i }: { impact: Impact }) {
  const next = i.milestones.find((m) => !m.reached_at);
  const reached = i.milestones.filter((m) => m.reached_at).length;
  return (
    <>
      {i.deposits === 0 ? (
        <p className="empty">
          Nothing weighed yet. Your first drop-off starts your record here, and every kilo counts towards your
          milestones.{" "}
          <Link to="/map" className="link">
            Find a drop-off point
          </Link>
        </p>
      ) : (
        <div className="impact__lead">
          <p className="figure-num impact__total">{kg(i.weight_g)}</p>
          <p className="impact__sub">
            of sorted recycling, weighed by staff over {i.deposits} {i.deposits === 1 ? "drop-off" : "drop-offs"}
            {i.first_at && <> since {date(i.first_at)}</>}.
          </p>
          <ul className="impact__bins" aria-label="By bin">
            {i.streams.map((s) => (
              <li key={s.stream_key} className={binInfo(s.stream_key).cls}>
                <BinBadge bin={s.stream_key} />
                <span className="impact__bar" aria-hidden>
                  <span
                    className="impact__fill"
                    style={{ width: `${Math.max(2, (s.weight_g / i.weight_g) * 100)}%` }}
                  />
                </span>
                <span className="num">{kg(s.weight_g)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="milestones">
        <h3 className="milestones__head">
          Milestones{" "}
          <span className="muted">
            {reached} of {i.milestones.length}
          </span>
        </h3>
        {next && <NextUp m={next} />}
        <ol className="milestones__list">
          {i.milestones.map((m) => (
            <li key={m.key} className={m.reached_at ? "milestone milestone--reached" : "milestone"}>
              <span className="milestone__mark" aria-hidden>
                {m.reached_at ? <Check size={16} /> : null}
              </span>
              <span className="milestone__title">{m.title}</span>
              <span className="milestone__when muted small-print">{m.reached_at ? date(m.reached_at) : sofar(m)}</span>
            </li>
          ))}
        </ol>
      </div>
    </>
  );
}

/** Where an unreached milestone stands, e.g. "13.65 kg of 50 kg" */
function sofar(m: Milestone) {
  if (m.kind === "grams") return `${kg(m.current)} of ${kg(m.goal)}`;
  const unit = m.kind === "bins" ? "bins" : "drop-offs";
  return `${m.current} of ${m.goal} ${unit}`;
}

/** How far the next milestone is, in the words of what it counts */
function NextUp({ m }: { m: Milestone }) {
  const left = m.goal - m.current;
  const togo =
    m.kind === "grams"
      ? `${kg(left)} to go`
      : m.kind === "bins"
        ? `${left} more ${left === 1 ? "bin" : "bins"} to go`
        : `${left} more ${left === 1 ? "drop-off" : "drop-offs"} to go`;
  return (
    <div className="milestones__next">
      <p className="label">Next up</p>
      <p>
        <span className="table__main">{m.title}.</span> {m.detail}
      </p>
      <div className="progress">
        <span className="progress__track" aria-hidden>
          <span className="progress__bar" style={{ width: `${(m.current / m.goal) * 100}%` }} />
        </span>
        <span className="muted small-print">{togo}</span>
      </div>
    </div>
  );
}
