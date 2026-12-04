import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import { Link } from "react-router";

import { api } from "../lib/api";
import { useMe } from "../lib/hooks";

import { CountUp } from "./CountUp";

/**
 * The front page's points strip, like a stock ticker (Phase 10): a resident's balance, what they earned this week,
 * and how far the next reward is. Everything in it comes from their real points; guests get the offer instead,
 * and staff (who do not earn points) get nothing.
 */
export function PointsTicker() {
  const { data: me } = useMe();
  const resident = me?.role === "resident";
  // The same keys the rewards and account pages use, so the numbers are shared, not fetched twice
  const card = useQuery({ queryKey: ["points", "card"], queryFn: api.card, enabled: resident });
  const rewards = useQuery({ queryKey: ["rewards"], queryFn: api.rewards, enabled: resident });

  if (me === undefined) return <p className="ticker ticker--empty" aria-hidden />;
  if (me === null) {
    return (
      <Link to="/signup" className="ticker">
        <span>
          <b>Sign up</b> and earn points for every kilogram you recycle{" "}
          <ArrowRight size={14} aria-hidden className="ticker__arrow" />
        </span>
      </Link>
    );
  }
  if (!resident || !card.data) return null;

  const balance = card.data.balance;
  const next = rewards.data
    ?.filter((r) => r.active && r.cost_points > balance)
    .sort((a, b) => a.cost_points - b.cost_points)[0];
  return (
    <Link to="/rewards" className="ticker">
      {/* Each item draws a dot before it; the clip hides the dot of whichever item starts a line, so a wrapped line
          never begins with one */}
      <span className="ticker__clip">
        <span className="ticker__items">
          <span>
            Your points{" "}
            <b>
              <CountUp to={balance} />
            </b>
          </span>{" "}
          {(card.data.week_points ?? 0) > 0 && (
            <span className="ticker__up">
              <span aria-hidden>▲ </span>+{card.data.week_points} this week
            </span>
          )}{" "}
          {next ? (
            <span>
              <b>{(next.cost_points - balance).toLocaleString("en-MY")}</b> to {next.name}
            </span>
          ) : (
            rewards.data && rewards.data.length > 0 && <span>Enough for any reward</span>
          )}
        </span>
      </span>
      <span className="visually-hidden">. See the rewards</span>
    </Link>
  );
}
